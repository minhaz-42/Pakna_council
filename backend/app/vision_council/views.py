"""
Vision Council Views
- Image upload
- Council session start
- SSE streaming
"""
import os
import uuid
import queue
import threading
from django.http import JsonResponse, StreamingHttpResponse, HttpResponseBadRequest
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST, require_GET
from .models import VisionCouncilImage, VisionCouncilSession

@csrf_exempt
@require_POST
def upload_image(request):
    file = request.FILES.get('image')
    if not file:
        return HttpResponseBadRequest('No image uploaded.')
    try:
        ext, size_mb = VisionCouncilImage.validate_file(file)
    except Exception as e:
        return HttpResponseBadRequest(str(e))
    is_dicom = ext == 'dcm'
    is_xray = False
    if is_dicom or 'xray' in file.name.lower():
        is_xray = True
    image_obj = VisionCouncilImage.objects.create(
        image=file,
        file_type=ext,
        size_mb=size_mb,
        is_xray=is_xray,
        is_dicom=is_dicom
    )
    return JsonResponse({'image_id': image_obj.id, 'url': image_obj.image.url, 'is_xray': is_xray, 'is_dicom': is_dicom})

@csrf_exempt
@require_POST
def start_council_session(request):
    import json
    data = json.loads(request.body)
    image_id = data.get('image_id')
    prompt = data.get('prompt')
    if not image_id or not prompt:
        return HttpResponseBadRequest('Missing image_id or prompt.')
    try:
        image_obj = VisionCouncilImage.objects.get(id=image_id)
    except VisionCouncilImage.DoesNotExist:
        return HttpResponseBadRequest('Image not found.')
    session_id = str(uuid.uuid4())
    session = VisionCouncilSession.objects.create(
        image=image_obj,
        prompt=prompt,
        session_id=session_id,
        status='running'
    )
    return JsonResponse({'session_id': session_id, 'status': 'running'})

@require_GET
def stream_council(request):
    session_id = request.GET.get('id')
    if not session_id:
        return HttpResponseBadRequest('Missing session id.')
    try:
        session = VisionCouncilSession.objects.get(session_id=session_id)
    except VisionCouncilSession.DoesNotExist:
        return HttpResponseBadRequest('Session not found.')
    from .model_runner import VisionCouncilOrchestrator
    model_names = os.getenv('PAKNA_VISION_COUNCIL_MODELS', 'llava').split(',')
    config = {}
    image_path = session.image.image.path
    prompt = session.prompt
    import json

    def event_stream():
        q = queue.Queue()

        def sse_callback(event_type, data):
            try:
                q.put(f'event: {event_type}\ndata: {json.dumps(data)}\n\n')
            except Exception:
                # best-effort; don't crash orchestrator on queue errors
                pass

        orchestrator = VisionCouncilOrchestrator(model_names, config)

        # Run orchestrator in a worker thread so we can yield events as they arrive
        def worker():
            try:
                results = orchestrator.run_council(image_path, prompt, sse_callback)
                orchestrator.synthesize(results, prompt, sse_callback)
            finally:
                q.put(None)  # sentinel to end stream

        t = threading.Thread(target=worker, daemon=True)
        t.start()

        # Yield events from the queue until sentinel
        while True:
            item = q.get()
            if item is None:
                break
            yield item

    response = StreamingHttpResponse(event_stream(), content_type='text/event-stream')
    response['Cache-Control'] = 'no-cache'
    return response
