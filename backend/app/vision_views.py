"""
Django views for the computer vision pipeline API.
"""

import json
import logging
import os
import threading
from django.http import StreamingHttpResponse, JsonResponse
from django.core.files.base import ContentFile
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from pathlib import Path
import tempfile

from .models import VisionAnalysisJob
from video_engine.sse import format_sse

logger = logging.getLogger(__name__)

try:
    from .vision_pipeline import VideoAnalyzer, FrameExtractor, serialize_analysis
    from .video_generation import VideoGenerationPipeline
    VISION_AVAILABLE = True
except ImportError:
    VISION_AVAILABLE = False
    logger.warning("Vision pipeline dependencies not available")

try:
    from celery import shared_task
    from video_engine.tasks import redis_client
    CELERY_AVAILABLE = True
except ImportError:
    CELERY_AVAILABLE = False
    logger.warning("Celery not available, using synchronous processing")


VISION_USE_CELERY = os.getenv("VISION_USE_CELERY", "false").lower() in {"1", "true", "yes", "on"}


@require_http_methods(["POST"])
@csrf_exempt
def vision_analyze_start(request):
    """Start a vision analysis job."""
    
    # Check if vision dependencies are available
    if not VISION_AVAILABLE:
        return JsonResponse({
            "error": "Vision pipeline dependencies not installed. "
                     "Install with: pip install opencv-python ultralytics torch torchvision numpy"
        }, status=503)
    
    try:
        video_file = request.FILES.get('video_file') if request.FILES else None
        video_source = request.POST.get('video_source', 'upload')
        
        if video_source == 'upload' and not video_file:
            return JsonResponse(
                {"error": "video_file required for upload source"},
                status=400,
            )

        # Create job
        job = VisionAnalysisJob.objects.create(
            user=request.user if request.user.is_authenticated else None,
            video_file=video_file,
            video_source=video_source,
            target_fps=float(request.POST.get('target_fps', 15.0)),
            max_duration=float(request.POST.get('max_duration', 10.0)),
            enable_yolo=request.POST.get('enable_yolo', 'true').lower() == 'true',
            annotate_output=request.POST.get('annotate_output', 'true').lower() == 'true',
            interpolate_frames=request.POST.get('interpolate_frames', 'false').lower() == 'true',
        )

        # Enqueue processing
        # Default behavior: run in-process (single-server) using a background thread.
        # Only use Celery if explicitly enabled AND available.
        job_id = str(job.id)
        if CELERY_AVAILABLE and VISION_USE_CELERY:
            vision_pipeline_task.delay(job_id)
        else:
            threading.Thread(target=process_vision_job, args=(job_id,), daemon=True).start()

        return JsonResponse({"job_id": job_id, "use_celery": bool(CELERY_AVAILABLE and VISION_USE_CELERY)}, status=202)

    except Exception as e:
        logger.exception("Error starting vision job")
        return JsonResponse({"error": str(e)}, status=500)


@require_http_methods(["GET"])
@csrf_exempt
def vision_analyze_status(request):
    """Stream vision analysis progress via SSE."""
    
    job_id = request.GET.get('job_id')
    if not job_id:
        return JsonResponse({"error": "job_id required"}, status=400)

    try:
        response = StreamingHttpResponse(
            sse_stream_generator(job_id),
            content_type="text/event-stream",
        )
        response['Cache-Control'] = 'no-cache'
        response['X-Accel-Buffering'] = 'no'
        return response
    except Exception as e:
        logger.exception("Error streaming vision status")
        return JsonResponse({"error": str(e)}, status=500)

@require_http_methods(["GET"])
@csrf_exempt
def vision_analyze_result(request):
    """Get analysis results."""
    
    job_id = request.GET.get('job_id')
    if not job_id:
        return JsonResponse({"error": "job_id required"}, status=400)

    try:
        job = VisionAnalysisJob.objects.get(id=job_id)
        
        result = {
            "job_id": str(job.id),
            "status": job.status,
            "created_at": job.created_at.isoformat(),
        }

        if job.status == "complete":
            result["analysis"] = job.analysis_result
            if job.output_video:
                result["output_video_url"] = job.output_video.url
        elif job.status == "failed":
            result["error"] = job.error

        return JsonResponse(result)

    except VisionAnalysisJob.DoesNotExist:
        return JsonResponse({"error": "Job not found"}, status=404)
    except Exception as e:
        logger.exception("Error getting vision result")
        return JsonResponse({"error": str(e)}, status=500)



# SSE Streaming
def sse_stream_generator(job_id: str):
    """Stream job updates via SSE."""
    import time
    
    if CELERY_AVAILABLE:
        channel = f"vision:job:{job_id}"
        pubsub = redis_client.pubsub()
        pubsub.subscribe(channel)
    else:
        pubsub = None

    last_db_check = time.time()
    
    try:
        # Immediate DB check
        try:
            job = VisionAnalysisJob.objects.get(id=job_id)
            if job.status == "complete":
                yield format_sse("complete", {
                    "analysis": job.analysis_result,
                    "output_video_url": job.output_video.url if job.output_video else None,
                })
                return
            elif job.status == "failed":
                yield format_sse("error", {"error": job.error or "Job failed"})
                return
        except VisionAnalysisJob.DoesNotExist:
            pass

        # Listen for updates
        while True:
            message = None
            if pubsub:
                message = pubsub.get_message(ignore_subscribe_messages=True)

            if message is None:
                # Periodic DB check
                now = time.time()
                if now - last_db_check > 0.5:
                    last_db_check = now
                    try:
                        job = VisionAnalysisJob.objects.get(id=job_id)
                        if job.status == "complete":
                            yield format_sse("complete", {
                                "analysis": job.analysis_result,
                                "output_video_url": job.output_video.url if job.output_video else None,
                            })
                            return
                        elif job.status == "failed":
                            yield format_sse("error", {"error": job.error or "Job failed"})
                            return
                    except VisionAnalysisJob.DoesNotExist:
                        pass
                time.sleep(0.1)
                continue

            # Got Redis message
            data = message.get("data")
            if isinstance(data, bytes):
                payload = data.decode("utf-8")
            else:
                payload = str(data)

            try:
                parsed = json.loads(payload)
                event_name = parsed.get("event") or "message"
                event_payload = parsed.get("payload") or {}
                yield format_sse(event_name, event_payload)
            except json.JSONDecodeError:
                pass

    except GeneratorExit:
        if pubsub:
            pubsub.close()


# Background processing task
def process_vision_job(job_id: str):
    """Process a vision analysis job."""
    def send_update(event: str, payload: dict):
        """Send SSE update."""
        if CELERY_AVAILABLE:
            try:
                channel = f"vision:job:{job_id}"
                message = json.dumps({"event": event, "payload": payload})
                redis_client.publish(channel, message)
            except Exception as e:
                logger.warning(f"Failed to publish update: {e}")
        logger.info(f"Vision job {job_id}: {event} - {payload}")

    try:
        job = VisionAnalysisJob.objects.get(id=job_id)
        job.status = "extracting"
        job.save()
        send_update("extracting", {"message": "Extracting frames..."})

        # Extract frames
        frames = None
        fps = None
        
        if job.video_source == "upload":
            if not job.video_file:
                raise ValueError("No video file for upload source")
            video_path = job.video_file.path
            logger.info(f"Processing uploaded video: {video_path}")
            
            # Check if file exists and has size
            if not os.path.exists(video_path):
                raise ValueError(f"Video file does not exist: {video_path}")
            file_size = os.path.getsize(video_path)
            logger.info(f"Video file size: {file_size} bytes")
            if file_size == 0:
                raise ValueError(f"Video file is empty: {video_path}")
                
            frames, fps = FrameExtractor.from_file(
                video_path,
                target_fps=job.target_fps,
                max_duration=job.max_duration,
            )
        elif job.video_source == "webcam":
            logger.info(f"Capturing from webcam for {job.max_duration}s at {job.target_fps} FPS")
            try:
                frames, fps = FrameExtractor.from_webcam(
                    duration=job.max_duration,
                    target_fps=job.target_fps,
                    camera_index=-1,  # Auto-detect available camera
                )
            except ValueError as e:
                error_msg = str(e)
                logger.error(f"Webcam capture failed: {error_msg}")
                raise ValueError(f"Webcam not available: {error_msg}")
        else:
            raise ValueError(f"Unsupported video source: {job.video_source}")

        if not frames:
            source_desc = f"file: {video_path}" if job.video_source == "upload" else "webcam"
            logger.error(f"No frames extracted from {source_desc}")
            logger.error(f"Video source: {job.video_source}, target_fps: {job.target_fps}, max_duration: {job.max_duration}")
            logger.error(f"Frame extraction failed - no frames returned from FrameExtractor")
            raise ValueError("No frames extracted")

        send_update("extracted", {
            "frame_count": len(frames),
            "fps": fps,
        })

        # Analyze
        job.status = "analyzing"
        job.save()
        send_update("analyzing", {"message": "Analyzing frames with CNN..."})

        analyzer = VideoAnalyzer(use_yolo=job.enable_yolo)
        
        def progress_cb(current, total):
            send_update("progress", {
                "stage": "analysis",
                "current": current,
                "total": total,
            })

        analysis_result = analyzer.analyze(
            frames,
            fps=fps,
            progress_callback=progress_cb,
        )

        send_update("analyzed", {
            "objects": analysis_result.objects,
            "motion": analysis_result.motion,
            "dominant_scene": analysis_result.dominant_scene,
        })

        # Generate video
        job.status = "generating"
        job.save()
        send_update("generating", {"message": "Generating output video..."})

        generator = VideoGenerationPipeline()
        
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "output.mp4"
            
            def gen_progress_cb(current, total):
                send_update("progress", {
                    "stage": "generation",
                    "current": current,
                    "total": total,
                })

            generator.generate(
                frames,
                analysis_result,
                str(output_path),
                fps=fps,
                annotate=job.annotate_output,
                apply_interpolation=job.interpolate_frames,
                progress_callback=gen_progress_cb,
            )

            # Save output video
            with open(output_path, 'rb') as f:
                job.output_video.save(
                    f"vision_{job_id}.mp4",
                    ContentFile(f.read()),
                    save=False,
                )

        # Save analysis result
        from .vision_pipeline import serialize_analysis
        job.analysis_result = serialize_analysis(analysis_result)
        job.status = "complete"
        job.save()

        send_update("complete", {
            "analysis": job.analysis_result,
            "output_video_url": job.output_video.url if job.output_video else None,
        })

        logger.info(f"Vision job {job_id} completed successfully")

    except Exception as e:
        logger.exception(f"Error processing vision job {job_id}")
        try:
            job = VisionAnalysisJob.objects.get(id=job_id)
            job.status = "failed"
            job.error = str(e)
            job.save()
        except:
            pass
        send_update("error", {"error": str(e)})


# Celery task
if CELERY_AVAILABLE:
    @shared_task
    def vision_pipeline_task(job_id: str):
        """Celery task for vision processing."""
        process_vision_job(job_id)
