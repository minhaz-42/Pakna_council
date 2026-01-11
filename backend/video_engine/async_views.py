import asyncio
import json
from typing import AsyncIterator
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.views import View
from django.conf import settings

try:
    import redis.asyncio as aioredis
except Exception:
    aioredis = None


async def sse_event_generator(job_id: str) -> AsyncIterator[bytes]:
    redis_url = getattr(settings, "REDIS_URL", "redis://localhost:6379/0")
    client = aioredis.from_url(redis_url)
    pubsub = client.pubsub()
    channel = f"video:job:{job_id}"
    await pubsub.subscribe(channel)
    try:
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message is None:
                await asyncio.sleep(0.1)
                continue
            data = message.get("data")
            if isinstance(data, bytes):
                payload = data.decode("utf-8")
            else:
                payload = str(data)
            event = json.dumps({"raw": payload})
            yield f"event: message\n data: {event}\n\n".encode("utf-8")
    finally:
        await pubsub.unsubscribe(channel)
        await client.close()


class AsyncStreamView(View):
    async def get(self, request: HttpRequest) -> HttpResponse:
        job_id = request.GET.get("id")
        if not job_id:
            return HttpResponseBadRequest("id query param required")

        async def streaming_response():
            async for chunk in sse_event_generator(job_id):
                yield chunk

        # Django doesn't support returning async generators directly in all versions.
        # We'll return a HttpResponse with content set to an async iterator if supported by ASGI.
        return HttpResponse(streaming_response(), content_type="text/event-stream")
