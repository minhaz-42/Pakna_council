import os
import sys
import subprocess
from pathlib import Path
from django.apps import AppConfig
from django.conf import settings


class VideoEngineConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "video_engine"
    verbose_name = "Pakna Video Engine"

    _poller_proc = None

    def ready(self):
        # Start the dev auto-poller when the Django dev server starts.
        # Only run in DEBUG and when the server was started with `runserver`.
        try:
            should_start = settings.DEBUG and "runserver" in sys.argv
        except Exception:
            should_start = False

        if not should_start:
            return

        # Locate the poller script at repo_root/scripts/auto_video_poller.py
        repo_root = Path(__file__).resolve().parents[3]
        script = repo_root / "scripts" / "auto_video_poller.py"
        if not script.exists():
            return

        python = sys.executable
        cmd = [python, str(script), "--interval", "3", "--limit", "1"]
        try:
            # Create a logs directory at repo root and write poller output there
            logs_dir = repo_root / "logs"
            try:
                logs_dir.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
            log_file = logs_dir / "poller.log"
            # Open the log file for append and forward stdout/stderr so we can `tail -f` it.
            lf = open(str(log_file), "a", buffering=1)
            proc = subprocess.Popen(cmd, stdout=lf, stderr=lf, close_fds=True)
            self._poller_proc = proc
        except Exception:
            # Best-effort: don't crash the server if starting the poller fails.
            self._poller_proc = None

