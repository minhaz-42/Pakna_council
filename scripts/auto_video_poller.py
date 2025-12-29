#!/usr/bin/env python3
"""
Auto video job poller (dev).

Finds queued `VideoJob` entries and invokes the management command
`process_video_job` for each using the current Python executable.

Run with the project's venv activated:
  python scripts/auto_video_poller.py --interval 5 --limit 1
"""
from __future__ import annotations

import os
import sys
import time
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"

sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pakna_council_backend.settings")

try:
    import django
    django.setup()
    from video_engine.models import VideoJob
except Exception as exc:  # pragma: no cover - environment problems
    print("Failed to initialize Django environment:", exc)
    raise


def poll(interval: int = 5, limit: int = 1) -> None:
    python = sys.executable
    print(f"Poller running (interval={interval}s limit={limit}) using python: {python}")
    while True:
        try:
            qs = VideoJob.objects.filter(status="queued").order_by("created_at")[:limit]
            for job in qs:
                print(f"Found queued job: {job.id} (prompt={str(job.prompt)[:60]!r})")
                # mark running to avoid race
                job.status = "running"
                job.save(update_fields=["status"])

                cmd = [python, str(BACKEND / "manage.py"), "process_video_job", str(job.id)]
                print("Running:", " ".join(cmd))
                proc = subprocess.Popen(cmd)
                proc.wait()
                print(f"Job {job.id} finished (exit {proc.returncode})")

            time.sleep(interval)
        except Exception as e:
            print("Poller error:", e)
            time.sleep(interval)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--interval", type=int, default=5)
    parser.add_argument("--limit", type=int, default=1)
    args = parser.parse_args()
    poll(args.interval, args.limit)
