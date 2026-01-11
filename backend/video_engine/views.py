import json
import os
import threading
from django.http import StreamingHttpResponse, JsonResponse, HttpResponseBadRequest
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from .serializers import VideoStartSerializer
from .models import VideoJob
from .tasks import video_pipeline, redis_client
from .sse import format_sse
try:
    from redis import Redis
except Exception:
    Redis = None


class StartVideoView(APIView):
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = VideoStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        requested_backend = (data.get("backend") or "").strip() or os.environ.get("VIDEO_BACKEND", "frames")

        params = data.get("user_params", {}) or {}
        # Promote common knobs into params for the pipeline
        if data.get("duration") is not None:
            params["duration"] = data.get("duration")
        if data.get("fps") is not None:
            params["fps"] = data.get("fps")
        if data.get("resolution") is not None:
            params["resolution"] = data.get("resolution")

        job = VideoJob.objects.create(prompt=data.get("prompt"), backend=requested_backend, params=params)

        # Enqueue async pipeline when Celery is available; otherwise run in a background thread.
        job_id = str(job.id)
        use_celery = os.getenv("VIDEO_USE_CELERY", "false").lower() in {"1", "true", "yes", "on"}
        delay = getattr(video_pipeline, "delay", None)
        if use_celery and callable(delay):
            delay(job_id)
        else:
            t = threading.Thread(target=video_pipeline, args=(job_id,), daemon=True)
            t.start()
        return JsonResponse({"job_id": str(job.id)}, status=202)


def sse_stream_generator(job_id: str):
    import time
    
    EVENT_LOG_KEY = "_event_log"
    
    channel = f"video:job:{job_id}"
    pubsub = None
    use_redis = False
    if redis_client is not None:
        try:
            pubsub = redis_client.pubsub()
            pubsub.subscribe(channel)
            use_redis = True
        except Exception:
            # Redis is optional; fall back to DB polling.
            pubsub = None
            use_redis = False
    last_db_check = time.time()
    
    last_seq = -1

    try:
        # Replay persisted event history for late connections.
        replayed_any = False
        try:
            job = VideoJob.objects.get(id=job_id)
            params = job.params if isinstance(job.params, dict) else {}
            log = params.get(EVENT_LOG_KEY)
            if isinstance(log, list) and log:
                try:
                    log = sorted([e for e in log if isinstance(e, dict)], key=lambda e: int(e.get("seq") or 0))
                except Exception:
                    log = [e for e in log if isinstance(e, dict)]
                for e in log:
                    try:
                        seq = int(e.get("seq") or 0)
                    except Exception:
                        seq = 0
                    if seq <= last_seq:
                        continue
                    ev_name = e.get("event") or "message"
                    payload = e.get("payload")
                    if not isinstance(payload, dict):
                        payload = {"raw": payload}
                    payload = dict(payload)
                    payload.setdefault("_seq", seq)
                    yield format_sse(ev_name, payload)
                    last_seq = max(last_seq, seq)
                    replayed_any = True

            # If job is already terminal, finish after replay (or emit a minimal terminal event if no log exists).
            if job.status == "complete" and job.result_url:
                if not replayed_any:
                    yield format_sse("complete", {"result_url": job.result_url})
                return
            if job.status == "failed":
                if not replayed_any:
                    yield format_sse("error", {"error": job.error or "Job failed"})
                return
        except VideoJob.DoesNotExist:
            pass
        
        # Listen for real-time updates using Redis when available; otherwise poll DB.
        while True:
            message = None
            if use_redis and pubsub is not None:
                try:
                    message = pubsub.get_message(ignore_subscribe_messages=True)
                except Exception:
                    message = None
                    use_redis = False
            
            if message is None:
                # No message: periodic DB fallback check (every 0.5s)
                now = time.time()
                if now - last_db_check > 0.5:
                    last_db_check = now
                    try:
                        job = VideoJob.objects.get(id=job_id)
                        # Prefer emitting persisted events from the DB-backed replay log.
                        params = job.params if isinstance(job.params, dict) else {}
                        log = params.get(EVENT_LOG_KEY)
                        if isinstance(log, list) and log:
                            try:
                                log = sorted([e for e in log if isinstance(e, dict)], key=lambda e: int(e.get("seq") or 0))
                            except Exception:
                                log = [e for e in log if isinstance(e, dict)]
                            for e in log:
                                try:
                                    seq = int(e.get("seq") or 0)
                                except Exception:
                                    seq = 0
                                if seq <= last_seq:
                                    continue
                                ev_name = e.get("event") or "message"
                                payload = e.get("payload")
                                if not isinstance(payload, dict):
                                    payload = {"raw": payload}
                                payload = dict(payload)
                                payload.setdefault("_seq", seq)
                                yield format_sse(ev_name, payload)
                                last_seq = max(last_seq, seq)
                        else:
                            # Legacy fallback when no event log exists: emit lightweight progress snapshot.
                            if job.status in ("planning", "submitted", "running"):
                                payload = {"status": job.status}
                                if isinstance(job.params, dict):
                                    pct = job.params.get("progress_percent")
                                    msg = job.params.get("progress_message")
                                    if pct is not None:
                                        payload["percent"] = pct
                                    if msg:
                                        payload["message"] = msg
                                yield format_sse("progress", payload)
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
                # De-dupe against replayed DB events when seq is available.
                seq = parsed.get("seq")
                try:
                    seq_int = int(seq) if seq is not None else None
                except Exception:
                    seq_int = None
                if seq_int is not None:
                    if seq_int <= last_seq:
                        continue
                    last_seq = max(last_seq, seq_int)
                    if isinstance(event_payload, dict):
                        event_payload = dict(event_payload)
                        event_payload.setdefault("_seq", seq_int)
                yield format_sse(event_name, event_payload)
                if event_name == "complete":
                    return
            except Exception:
                yield format_sse("message", {"raw": payload})
    finally:
        if pubsub is not None:
            try:
                pubsub.unsubscribe(channel)
            except Exception:
                pass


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
