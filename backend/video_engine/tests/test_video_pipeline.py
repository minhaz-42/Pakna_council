import json
from django.test import TestCase

from video_engine.models import VideoJob
from video_engine import tasks


class VideoPipelineTest(TestCase):
    def test_pipeline_flow(self):
        job = VideoJob.objects.create(prompt="A cat skateboarding across a sunny plaza", backend="runpod")

        events = []

        def fake_publish(job_id, event, payload, event_id=None):
            events.append((event, payload))

        # Patch publish_event to capture events
        tasks.publish_event = fake_publish

        # Stub Ollama outputs
        def fake_call_ollama(model, prompt, timeout=2.0):
            if model.startswith("gemma"):
                return json.dumps({
                    "title": "Cat Skate",
                    "duration": 6,
                    "fps": 16,
                    "resolution": "480p",
                    "mood": "playful",
                    "scenes": [{"id": "s1", "start": 0, "end": 6, "description": "cat on skateboard", "camera_motion": "pan", "lighting": "bright", "transition_to_next": "cut"}],
                })
            else:
                return json.dumps({"final_prompt": "A playful cat skateboarding in a sunny plaza", "params": {"fps": 16, "resolution": "480p", "steps": 30}})

        tasks.call_ollama = fake_call_ollama

        # Replace RunPodAdapter used by tasks with a dummy implementation
        class DummyAdapter:
            def __init__(self, api_key=None):
                pass

            def start_generation(self, job_id, prompt, params):
                return {"sim": True, "job_id": job_id}

            def stream_events(self, handle):
                yield {"percent": 0, "message": "started"}
                yield {"percent": 50, "message": "half"}
                yield {"percent": 100, "message": "done"}

            def get_result(self, handle):
                return {"url": f"https://example.com/videos/{handle.get('job_id')}.mp4"}

        tasks.RunPodAdapter = lambda api_key=None: DummyAdapter()

        # Execute task synchronously by calling the task's run method
        tasks.video_pipeline.run(None, str(job.id))

        job.refresh_from_db()
        self.assertEqual(job.status, "complete")
        self.assertIsNotNone(job.result_url)

        event_names = [e[0] for e in events]
        self.assertIn("plan", event_names)
        self.assertIn("prompt", event_names)
        self.assertIn("progress", event_names)
        self.assertIn("complete", event_names)
