import json
from django.http import StreamingHttpResponse, JsonResponse, HttpResponseBadRequest
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from .serializers import VideoStartSerializer
from .models import VideoJob
from .tasks import video_pipeline, redis_client
from .sse import format_sse
from redis import Redis


class StartVideoView(APIView):
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = VideoStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        job = VideoJob.objects.create(prompt=data.get("prompt"), backend=data.get("backend", "runpod"), params=data.get("user_params", {}))
        # enqueue async pipeline
        video_pipeline.delay(str(job.id))
        return JsonResponse({"job_id": str(job.id)}, status=202)


def sse_stream_generator(job_id: str):
    import time
    
    channel = f"video:job:{job_id}"
    pubsub = redis_client.pubsub()
    pubsub.subscribe(channel)
    last_db_check = time.time()
    
    try:
        # First, check DB immediately for already-completed jobs
        try:
            job = VideoJob.objects.get(id=job_id)
            if job.status == "complete" and job.result_url:
                yield format_sse("complete", {"result_url": job.result_url})
                return
            elif job.status == "failed":
                yield format_sse("error", {"error": job.error or "Job failed"})
                return
        except VideoJob.DoesNotExist:
            pass
        
        # Listen for real-time updates using get_message with polling
        while True:
            message = pubsub.get_message(ignore_subscribe_messages=True)
            
            if message is None:
                # No message: periodic DB fallback check (every 0.5s)
                now = time.time()
                if now - last_db_check > 0.5:
                    last_db_check = now
                    try:
                        job = VideoJob.objects.get(id=job_id)
                        if job.status == "complete" and job.result_url:
                            yield format_sse("complete", {"result_url": job.result_url})
                            return
                        elif job.status == "failed":
                            yield format_sse("error", {"error": job.error or "Job failed"})
                            return
                    except VideoJob.DoesNotExist:
                        pass
                # Sleep briefly to avoid busy-waiting
                time.sleep(0.1)
                continue
            
            # Got a message from Redis
            data = message.get("data")
            if isinstance(data, bytes):
                payload = data.decode("utf-8")
            else:
                payload = str(data)
            
            try:
                parsed = json.loads(payload)
                event_name = parsed.get("event") or "message"
                event_payload = parsed.get("payload") if isinstance(parsed.get("payload"), dict) else {"raw": parsed.get("payload")}
                yield format_sse(event_name, event_payload)
                if event_name == "complete":
                    return
            except Exception:
                yield format_sse("message", {"raw": payload})
    finally:
        pubsub.unsubscribe(channel)


def stream_view(request):
    job_id = request.GET.get("id")
    if not job_id:
        return HttpResponseBadRequest("id query param required")
    response = StreamingHttpResponse(sse_stream_generator(job_id), content_type="text/event-stream")
    response['Cache-Control'] = 'no-cache'
    return response


def status_view(request):
    """Return JSON status for a given VideoJob id.

    Response: { id, status, error, result_url }
    """
    job_id = request.GET.get("id")
    if not job_id:
        return HttpResponseBadRequest("id query param required")
    try:
        job = VideoJob.objects.get(id=job_id)
    except VideoJob.DoesNotExist:
        return JsonResponse({"error": "not found"}, status=404)
    return JsonResponse({
        "id": str(job.id),
        "status": job.status,
        "error": job.error,
        "result_url": job.result_url,
    })
