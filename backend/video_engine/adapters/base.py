from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any, Dict, Iterator


class BaseVideoBackendAdapter(ABC):
    """Abstract base class for video backend adapters.

    Implementations must normalize progress events into a common dict form:
    { "percent": int, "message": str, "thumbnail_url": Optional[str] }
    """

    @abstractmethod
    def start_generation(self, job_id: str, prompt: str, params: Dict[str, Any]) -> Any:
        """Submit a job to the backend and return a backend handle."""

    @abstractmethod
    def stream_events(self, handle: Any) -> Iterator[Dict[str, Any]]:
        """Yield normalized progress event dicts until completion."""

    @abstractmethod
    def get_result(self, handle: Any) -> Dict[str, Any]:
        """Return final result metadata, at minimum `url` key."""

    @abstractmethod
    def cancel(self, handle: Any) -> bool:
        """Attempt to cancel a running job."""
