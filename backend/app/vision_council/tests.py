import pytest
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile

@pytest.mark.django_db
def test_vision_council_upload(client):
    img = SimpleUploadedFile("test.jpg", b"fakeimg", content_type="image/jpeg")
    response = client.post(reverse("vision_council_upload"), {"image": img})
    assert response.status_code == 200
    data = response.json()
    assert "image_id" in data
    assert "url" in data

@pytest.mark.django_db
def test_vision_council_stream_start(client):
    img = SimpleUploadedFile("test.jpg", b"fakeimg", content_type="image/jpeg")
    upload = client.post(reverse("vision_council_upload"), {"image": img})
    image_id = upload.json()["image_id"]
    response = client.post(
        reverse("vision_council_stream_start"),
        data={"image_id": image_id, "prompt": "What is in this image?"},
        content_type="application/json",
    )
    assert response.status_code == 200
    data = response.json()
    assert "session_id" in data

@pytest.mark.django_db
def test_vision_council_stream(client):
    img = SimpleUploadedFile("test.jpg", b"fakeimg", content_type="image/jpeg")
    upload = client.post(reverse("vision_council_upload"), {"image": img})
    image_id = upload.json()["image_id"]
    start = client.post(
        reverse("vision_council_stream_start"),
        data={"image_id": image_id, "prompt": "Describe."},
        content_type="application/json",
    )
    session_id = start.json()["session_id"]
    response = client.get(reverse("vision_council_stream") + f"?id={session_id}")
    assert response.status_code == 200
    assert response.streaming


@pytest.mark.django_db
def test_vision_council_stream_mocked_orchestrator(client, monkeypatch):
    # Upload image and start session
    img = SimpleUploadedFile("test.jpg", b"fakeimg", content_type="image/jpeg")
    upload = client.post(reverse("vision_council_upload"), {"image": img})
    image_id = upload.json()["image_id"]
    start = client.post(
        reverse("vision_council_stream_start"),
        data={"image_id": image_id, "prompt": "Describe."},
        content_type="application/json",
    )
    session_id = start.json()["session_id"]

    # Monkeypatch the orchestrator to produce predictable SSE events
    class FakeOrchestrator:
        def __init__(self, model_names, config):
            self.model_names = model_names

        def run_council(self, image_path, prompt, sse_callback):
            results = {}
            for name in self.model_names:
                sse_callback('model_start', {'model': name})
                sse_callback('model_token', {'model': name, 'token': 'foo'})
                sse_callback('model_token', {'model': name, 'token': 'bar'})
                sse_callback('model_done', {'model': name})
                sse_callback('model_answer', {'model': name, 'answer': f'{name}-answer'})
                results[name] = f'{name}-answer'
            return results

        def synthesize(self, results, prompt, sse_callback):
            sse_callback('synthesis_start', {})
            sse_callback('synthesis_token', {'token': 'final'})
            sse_callback('synthesis_done', {'answer': 'final-answer'})

    import backend.app.vision_council.model_runner as mr
    monkeypatch.setattr(mr, 'VisionCouncilOrchestrator', FakeOrchestrator)

    response = client.get(reverse("vision_council_stream") + f"?id={session_id}")
    assert response.status_code == 200
    # Collect streamed bytes into a single string
    body = b"".join(list(response.streaming_content))
    text = body.decode('utf-8', errors='ignore')
    assert 'event: model_start' in text
    assert 'event: model_token' in text
    assert 'event: model_answer' in text
    assert 'event: synthesis_done' in text
