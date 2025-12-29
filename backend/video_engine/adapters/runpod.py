from typing import Any, Dict, Iterator
import os
import time
import requests
from .base import BaseVideoBackendAdapter


class RunPodAdapter(BaseVideoBackendAdapter):
    """RunPod-style adapter.

    Usage:
      - Set `RUNPOD_API_URL` to the job submission endpoint (full URL).
      - Optionally set `RUNPOD_STATUS_URL` as a base for polling (format: https://api/.../status)
      - Set `RUNPOD_API_KEY` for Bearer auth when required.

    The adapter is defensive and will try multiple common response shapes. For
    local development without a real backend, omit `RUNPOD_API_URL` and the
    adapter will simulate progress and return a synthetic URL.
    """

    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.environ.get("RUNPOD_API_KEY")
        # `RUNPOD_API_URL` should be the full submission endpoint (POST)
        self.base_url = os.environ.get("RUNPOD_API_URL")
        # Optional status base URL; will try multiple candidate endpoints
        self.status_url = os.environ.get("RUNPOD_STATUS_URL")

    def _headers(self) -> Dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def start_generation(self, job_id: str, prompt: str, params: Dict[str, Any]) -> Dict[str, Any]:
        # Simulator when not configured
        if not self.base_url:
            return {"sim": True, "job_id": job_id}

        payload = {"prompt": prompt, "params": params, "job_id": job_id}
        resp = requests.post(self.base_url, json=payload, headers=self._headers(), timeout=30)
        resp.raise_for_status()
        data = resp.json()

        # Normalize handle keys
        handle: Dict[str, Any] = {}
        handle["id"] = data.get("id") or data.get("job_id") or data.get("task_id")
        handle["status_url"] = data.get("status_url") or data.get("status_endpoint")
        handle["result_url"] = data.get("result_url") or data.get("output_url") or data.get("download_url")
        handle["cancel_url"] = data.get("cancel_url")
        handle["raw"] = data
        return handle

    def stream_events(self, handle: Dict[str, Any]) -> Iterator[Dict[str, Any]]:
        # Simulated progress for local/dev
        if handle.get("sim"):
            for p in range(0, 101, 10):
                yield {"percent": p, "message": f"simulated {p}%"}
                time.sleep(0.15)
            return

        # Build candidate status endpoints and pick the first working one
        candidates = []
        if handle.get("status_url"):
            candidates.append(handle.get("status_url"))
        if self.status_url and handle.get("id"):
            candidates.append(f"{self.status_url.rstrip('/')}/{handle.get('id')}")
        if self.base_url and handle.get("id"):
            candidates.append(f"{self.base_url.rstrip('/')}/{handle.get('id')}")

        status_endpoint = None
        for c in candidates:
            try:
                r = requests.head(c, headers=self._headers(), timeout=5)
                if r.status_code < 400:
                    status_endpoint = c
                    break
            except Exception:
                continue

        if not status_endpoint:
            # provide a single submission ack if no endpoint found
            yield {"percent": 0, "message": "submitted"}
            return

        # Poll until completion
        while True:
            resp = requests.get(status_endpoint, headers=self._headers(), timeout=20)
            resp.raise_for_status()
            data = resp.json()

            # Normalize progress
            percent = None
            for key in ("percent", "progress", "progress_percent"):
                if key in data:
                    try:
                        percent = int(data.get(key) or 0)
                    except Exception:
                        percent = None
                    break
            status = (data.get("status") or data.get("state") or "running").lower()
            thumbnail = data.get("thumbnail") or data.get("preview")

            yield {"percent": percent if percent is not None else 0, "message": status, "thumbnail_url": thumbnail}

            if status in ("complete", "finished", "succeeded") or (percent is not None and percent >= 100):
                break
            time.sleep(1)

    def get_result(self, handle: Dict[str, Any]) -> Dict[str, Any]:
        if handle.get("sim"):
            # Return a small public sample MP4 so the UI can play and download it
            sample = os.environ.get("PAKNA_SIMULATOR_VIDEO_URL", "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4")
            return {"url": sample, "metadata": {"sim": True, "job_id": handle.get('job_id')}}

        # If already present
        if handle.get("result_url"):
            return {"url": handle.get("result_url"), "metadata": handle.get("raw")}

        # Try common result endpoints
        candidates = []
        if handle.get("result_url"):
            candidates.append(handle.get("result_url"))
        if self.base_url and handle.get("id"):
            candidates.append(f"{self.base_url.rstrip('/')}/{handle.get('id')}/result")
            candidates.append(f"{self.base_url.rstrip('/')}/result/{handle.get('id')}")
        if self.status_url and handle.get("id"):
            candidates.append(f"{self.status_url.rstrip('/')}/{handle.get('id')}")

        for c in candidates:
            try:
                resp = requests.get(c, headers=self._headers(), timeout=20)
                resp.raise_for_status()
                data = resp.json()
                for k in ("result_url", "output_url", "download_url", "url", "output"):
                    if k in data:
                        val = data.get(k)
                        if isinstance(val, dict) and "url" in val:
                            return {"url": val.get("url"), "metadata": data}
                        return {"url": val, "metadata": data}
            except Exception:
                continue

        return {"url": None, "metadata": handle.get("raw")}

    def cancel(self, handle: Dict[str, Any]) -> bool:
        if handle.get("sim"):
            return True
        cancel_endpoint = handle.get("cancel_url")
        if cancel_endpoint:
            try:
                resp = requests.post(cancel_endpoint, headers=self._headers(), timeout=10)
                return resp.status_code == 200
            except Exception:
                return False
        return False
from typing import Any, Dict, Iterator
import os
import time
import requests
from .base import BaseVideoBackendAdapter


class RunPodAdapter(BaseVideoBackendAdapter):
    """Concrete RunPod-like adapter with a configurable submit/poll API.

    Configuration via environment variables:
      RUNPOD_API_URL - base URL for submit endpoint (POST /submit)
      RUNPOD_STATUS_URL - base URL for status polling (GET /status/<id>)
      RUNPOD_API_KEY - optional auth key

    If no RUNPOD_API_URL is set, the adapter falls back to a local simulator
    that emits progress and returns a synthetic URL. This makes it safe to
    run in dev environments.
    """

    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.environ.get("RUNPOD_API_KEY")
        self.base_url = os.environ.get("RUNPOD_API_URL")
        self.status_url = os.environ.get("RUNPOD_STATUS_URL")

    def _headers(self):
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def start_generation(self, job_id: str, prompt: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if not self.base_url:
            # simulator handle
            return {"sim": True, "job_id": job_id}

        payload = {"prompt": prompt, "params": params, "job_id": job_id}
        resp = requests.post(self.base_url, json=payload, headers=self._headers(), timeout=10)
        resp.raise_for_status()
        data = resp.json()
        # Expect backend to return {"id": "...", "status_url": "..."}
        return data

    def stream_events(self, handle: Dict[str, Any]) -> Iterator[Dict[str, Any]]:
        if handle.get("sim"):
            # simple simulated progress
            for p in range(0, 101, 10):
                yield {"percent": p, "message": f"simulated {p}%"}
                time.sleep(0.2)
            return

        # Poll status endpoint if provided
        status_endpoint = handle.get("status_url") or (self.status_url and f"{self.status_url}/{handle.get('id')}")
        if not status_endpoint:
            # best-effort single progress event
            yield {"percent": 0, "message": "submitted"}
            return

        while True:
            resp = requests.get(status_endpoint, headers=self._headers(), timeout=10)
            resp.raise_for_status()
            data = resp.json()
            # Expected structure: { percent: int, status: 'running'|'complete', thumbnail: url }
            yield {"percent": data.get("percent", 0), "message": data.get("status", "running"), "thumbnail_url": data.get("thumbnail")}
            if data.get("status") == "complete":
                break
            time.sleep(1)

    def get_result(self, handle: Dict[str, Any]) -> Dict[str, Any]:
        if handle.get("sim"):
            sample = os.environ.get("PAKNA_SIMULATOR_VIDEO_URL", "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4")
            return {"url": sample, "metadata": {"sim": True, "job_id": handle.get('job_id')}}

        # Try to fetch final result
        if handle.get("result_url"):
            return {"url": handle.get("result_url")}

        # If backend supports a result endpoint, try it
        result_endpoint = handle.get("result_url") or (self.base_url and f"{self.base_url}/result/{handle.get('id')}")
        if result_endpoint:
            resp = requests.get(result_endpoint, headers=self._headers(), timeout=10)
            resp.raise_for_status()
            return resp.json()

        return {"url": None}

    def cancel(self, handle: Dict[str, Any]) -> bool:
        if handle.get("sim"):
            return True
        cancel_endpoint = handle.get("cancel_url")
        if cancel_endpoint:
            resp = requests.post(cancel_endpoint, headers=self._headers(), timeout=5)
            return resp.status_code == 200
        return False

