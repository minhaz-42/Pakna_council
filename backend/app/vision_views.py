"""
Django views for the computer vision pipeline API.
"""

import json
import logging
import os
import threading
import cv2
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
    from .video_generation import (
        VideoGenerationPipeline,
        build_multicam_grid_frames,
        build_multicam_grid_frames_annotated,
    )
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


def _parse_bool(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _parse_council_models(value: str | None) -> list[str]:
    """Accept JSON array string or comma-separated list."""
    if not value:
        return []
    raw = str(value).strip()
    if not raw:
        return []
    if raw.startswith("["):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x).strip()]
        except Exception:
            return []
    return [part.strip() for part in raw.split(",") if part.strip()]


def _parse_int_list(value: str | None) -> list[int]:
    if not value:
        return []
    raw = str(value).strip()
    if not raw:
        return []
    if raw.startswith("["):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                out: list[int] = []
                for x in parsed:
                    try:
                        out.append(int(x))
                    except Exception:
                        continue
                return out
        except Exception:
            return []
    out = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(int(part))
        except Exception:
            continue
    return out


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
            camera_indices=_parse_int_list(request.POST.get('camera_indices')),
            target_fps=float(request.POST.get('target_fps', 15.0)),
            max_duration=float(request.POST.get('max_duration', 10.0)),
            enable_yolo=_parse_bool(request.POST.get('enable_yolo', 'true'), default=True),
            enable_council=_parse_bool(request.POST.get('enable_council', 'false'), default=False),
            council_models=_parse_council_models(request.POST.get('council_models')),
            enable_emotion=_parse_bool(request.POST.get('enable_emotion', 'false'), default=False),
            annotate_output=_parse_bool(request.POST.get('annotate_output', 'true'), default=True),
            interpolate_frames=_parse_bool(request.POST.get('interpolate_frames', 'false'), default=False),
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
        active_camera_indices = None
        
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
        elif job.video_source == "multicam":
            camera_indices = list(getattr(job, "camera_indices", []) or [])
            if not camera_indices:
                # Default to first 2 indices; most laptops have 0 only.
                camera_indices = [0, 1]

            send_update("extracting", {"message": f"Capturing from cameras: {camera_indices}"})

            import time
            import threading

            per_cam_frames: dict[int, list] = {}
            per_cam_fps: dict[int, float] = {}
            per_cam_err: dict[int, str] = {}

            def _capture_one(idx: int):
                try:
                    cap = cv2.VideoCapture(idx)
                    if not cap.isOpened():
                        raise ValueError(f"Cannot open camera {idx}")

                    cap.set(cv2.CAP_PROP_FPS, float(job.target_fps))
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

                    # Warmup
                    ok = False
                    for _ in range(5):
                        ret, _frame = cap.read()
                        if ret:
                            ok = True
                            break
                        time.sleep(0.05)
                    if not ok:
                        raise ValueError(f"Camera {idx} not responding")

                    source_fps = cap.get(cv2.CAP_PROP_FPS) or float(job.target_fps)

                    frames_local: list = []
                    start = time.time()
                    # Simple time-based capture at roughly target fps
                    interval = 1.0 / max(1.0, float(job.target_fps))
                    next_t = start
                    while True:
                        now = time.time()
                        if now - start >= float(job.max_duration):
                            break
                        if now < next_t:
                            time.sleep(min(0.01, next_t - now))
                            continue
                        ret, frame = cap.read()
                        if ret:
                            frames_local.append(frame)
                        next_t += interval

                    cap.release()
                    per_cam_frames[idx] = frames_local
                    per_cam_fps[idx] = float(job.target_fps)
                except Exception as e:
                    per_cam_err[idx] = str(e)

            def _run_capture(indices: list[int]):
                per_cam_frames.clear()
                per_cam_fps.clear()
                per_cam_err.clear()

                threads = [threading.Thread(target=_capture_one, args=(idx,), daemon=True) for idx in indices]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()

                working = [idx for idx in indices if per_cam_frames.get(idx)]
                return working

            working_indices = _run_capture(camera_indices)

            if per_cam_err:
                # Still proceed if at least 1 camera worked
                logger.warning(f"Multi-cam capture errors: {per_cam_err}")

            if not working_indices:
                # Probe common indices and retry automatically if we find any.
                probed_available: list[int] = []
                for idx in range(0, 10):
                    try:
                        cap = cv2.VideoCapture(idx)
                        if cap.isOpened():
                            ret, _ = cap.read()
                            if ret:
                                probed_available.append(idx)
                        cap.release()
                    except Exception:
                        try:
                            cap.release()
                        except Exception:
                            pass

                if probed_available and set(probed_available) != set(camera_indices):
                    send_update("warning", {
                        "message": f"Requested cameras {camera_indices} unavailable; falling back to detected cameras {probed_available}."
                    })
                    logger.warning(
                        "Requested cameras %s unavailable; retrying with detected cameras %s",
                        camera_indices,
                        probed_available,
                    )
                    working_indices = _run_capture(probed_available)
                    camera_indices = probed_available

                if not working_indices:
                    hint = (
                        f" Available camera indices detected: {probed_available}."
                        if probed_available
                        else " No camera indices detected (0-9)."
                    )
                    raise ValueError(
                        f"No cameras produced frames for requested indices {camera_indices}. "
                        f"Errors: {per_cam_err}.{hint} "
                        "Tip: on most laptops, try camera_indices=0, and close apps like Zoom/Meet that may be using the camera."
                    )

            active_camera_indices = working_indices

            # Normalize: align by shortest stream
            streams = [per_cam_frames[idx] for idx in working_indices]
            min_len = min(len(s) for s in streams)
            streams = [s[:min_len] for s in streams]
            frames = streams  # NOTE: in multicam mode, frames is list-of-streams
            fps = float(job.target_fps)
        else:
            raise ValueError(f"Unsupported video source: {job.video_source}")

        if not frames:
            source_desc = f"file: {video_path}" if job.video_source == "upload" else "webcam"
            logger.error(f"No frames extracted from {source_desc}")
            logger.error(f"Video source: {job.video_source}, target_fps: {job.target_fps}, max_duration: {job.max_duration}")
            logger.error(f"Frame extraction failed - no frames returned from FrameExtractor")
            raise ValueError("No frames extracted")

        if job.video_source == "multicam":
            send_update("extracted", {
                "camera_count": len(frames),
                "frame_count": min(len(s) for s in frames) if frames else 0,
                "fps": fps,
            })
        else:
            send_update("extracted", {
                "frame_count": len(frames),
                "fps": fps,
            })

        # Analyze
        job.status = "analyzing"
        job.save()
        send_update("analyzing", {"message": "Analyzing frames with CNN..."})

        analyzer = VideoAnalyzer(
            use_yolo=job.enable_yolo,
            enable_council=getattr(job, "enable_council", False),
            council_models=getattr(job, "council_models", None) or None,
            enable_emotion=getattr(job, "enable_emotion", False),
        )
        
        def progress_cb(current, total):
            send_update("progress", {
                "stage": "analysis",
                "current": current,
                "total": total,
            })

        if job.video_source == "multicam":
            per_camera = []
            per_camera_objs = []
            # Reuse the same analyzer instance so YOLO/council models load only once.
            total_cams = len(frames)
            total_frames_per_cam = len(frames[0]) if frames and frames[0] else 0

            for cam_i, stream_frames in enumerate(frames):
                def cam_progress_cb(current, total, cam_index=cam_i):
                    # Per-camera progress (useful for debugging)
                    send_update("progress", {
                        "stage": "analysis",
                        "camera": cam_index,
                        "current": current,
                        "total": total,
                    })

                    # Overall progress (so UI always advances)
                    overall_total = max(1, total_cams * (total_frames_per_cam or total))
                    overall_current = cam_index * (total_frames_per_cam or total) + current
                    send_update("progress", {
                        "stage": "analysis_overall",
                        "current": overall_current,
                        "total": overall_total,
                    })

                res = analyzer.analyze(stream_frames, fps=fps, progress_callback=cam_progress_cb)
                per_camera_objs.append(res)
                per_camera.append(serialize_analysis(res))

                # Mark camera complete
                send_update("progress", {
                    "stage": "analysis_overall",
                    "current": min((cam_i + 1) * (total_frames_per_cam or len(stream_frames)), total_cams * (total_frames_per_cam or len(stream_frames))),
                    "total": max(1, total_cams * (total_frames_per_cam or len(stream_frames))),
                })

            # Build a compact combined result used by frontend (same top-level keys).
            union_objects = sorted({obj for cam in per_camera for obj in (cam.get("objects") or [])})
            motion_any = any(bool(cam.get("motion")) for cam in per_camera)
            dominant_scene = per_camera[0].get("dominant_scene") if per_camera else "unknown"
            activity_summary = f"Multicam ({len(per_camera)} streams). Objects: {', '.join(union_objects[:5]) or 'none'}. Motion: {'Yes' if motion_any else 'No'}."

            # Aggregate emotion summary (if enabled)
            emo_counts: dict[str, int] = {}
            faces_total = 0
            for cam in per_camera:
                try:
                    emo = (cam.get("meta") or {}).get("emotion") or {}
                    dist = emo.get("distribution") or {}
                    if isinstance(dist, dict):
                        for k, v in dist.items():
                            try:
                                emo_counts[str(k)] = emo_counts.get(str(k), 0) + int(v)
                            except Exception:
                                continue
                    faces_total += int(emo.get("faces_total") or 0)
                except Exception:
                    continue
            dominant_emotion = max(emo_counts, key=emo_counts.get) if emo_counts else None

            analysis_result = {
                "duration": per_camera[0].get("duration") if per_camera else "0.0s",
                "fps": fps,
                "frame_count": per_camera[0].get("frame_count") if per_camera else 0,
                "objects": union_objects,
                "motion": motion_any,
                "motion_frames": 0,
                "dominant_scene": dominant_scene,
                "activity_summary": activity_summary,
                "confidence_scores": {"object_detection": 0.95, "motion_detection": 0.9, "scene_classification": 0.75},
                "meta": {
                    "multicam": True,
                    "camera_count": len(per_camera),
                    "camera_indices": active_camera_indices or list(range(len(per_camera))),
                    "per_camera": per_camera,
                    "emotion": {
                        "dominant": dominant_emotion,
                        "distribution": emo_counts,
                        "faces_total": faces_total,
                    } if dominant_emotion or faces_total else {"faces_total": faces_total} if faces_total else {},
                },
                "frames_count": per_camera[0].get("frames_count") if per_camera else 0,
            }
        else:
            analysis_obj = analyzer.analyze(
                frames,
                fps=fps,
                progress_callback=progress_cb,
            )
            analysis_result = analysis_obj

        if job.video_source == "multicam":
            send_update("analyzed", {
                "objects": analysis_result.get("objects"),
                "motion": analysis_result.get("motion"),
                "dominant_scene": analysis_result.get("dominant_scene"),
                "camera_count": (analysis_result.get("meta") or {}).get("camera_count"),
            })
        else:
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

            if job.video_source == "multicam":
                # Build a single grid video. For now, we do not overlay per-tile boxes
                # unless annotate_output is enabled.
                if job.annotate_output:
                    grid_frames = build_multicam_grid_frames_annotated(
                        frames,
                        per_camera_objs,
                        camera_labels=active_camera_indices,
                    )
                else:
                    grid_frames = build_multicam_grid_frames(frames)
                from .video_generation import VideoConstructor
                VideoConstructor.build_output_video(
                    grid_frames,
                    str(output_path),
                    fps=fps,
                    apply_interpolation=job.interpolate_frames,
                    apply_smoothing=True,
                )
            else:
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
        if job.video_source == "multicam":
            job.analysis_result = analysis_result
        else:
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
