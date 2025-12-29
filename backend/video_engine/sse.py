import json
from typing import Optional


def format_sse(event: str, data: dict, event_id: Optional[str] = None) -> str:
    """Return a string formatted for Server-Sent Events.

    Args:
        event: event name
        data: JSON-serializable payload
        event_id: optional id
    """
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    payload = json.dumps(data, default=str)
    for chunk in payload.splitlines():
        lines.append(f"data: {chunk}")
    lines.append("")
    return "\n".join(lines) + "\n"
