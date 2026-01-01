from django.apps import AppConfig


def _should_print_startup_diagnostics() -> bool:
    """Only print once for the actual runserver process.

    Django's autoreloader imports apps twice; RUN_MAIN=true is the reloader child.
    """
    import os
    import sys

    if os.getenv("RUN_MAIN") != "true":
        return False
    argv = " ".join(sys.argv or [])
    return "runserver" in argv


def _print_startup_diagnostics() -> None:
    import json
    import os
    import time
    import urllib.error
    import urllib.request

    from . import views

    def _safe_get_json(url: str, timeout_s: float, retries: int = 1) -> tuple[bool, dict | None, str | None]:
        last_err: str | None = None
        for attempt in range(max(1, int(retries))):
            try:
                req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
                with urllib.request.urlopen(req, timeout=max(1, float(timeout_s))) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                    data = json.loads(raw) if raw else None
                    return True, data if isinstance(data, dict) else None, None
            except urllib.error.URLError as exc:
                last_err = str(getattr(exc, "reason", exc))
            except Exception as exc:
                last_err = str(exc)

            # Small backoff for cold-starting Ollama.
            time.sleep(0.25 + 0.25 * attempt)

        return False, None, last_err

    # Small delay so the startup banner prints first.
    time.sleep(0.25)

    enabled = os.getenv("PAKNA_STARTUP_DIAGNOSTICS", "1").strip().lower() not in {"0", "false", "no", "off"}
    if not enabled:
        return

    print("\n=== Pakna startup checks ===")

    # Ollama
    ollama_timeout_s = float(os.getenv("PAKNA_OLLAMA_STARTUP_TIMEOUT_S", "6"))
    ollama_retries = int(os.getenv("PAKNA_OLLAMA_STARTUP_RETRIES", "3"))
    ok, data, err = _safe_get_json(
        f"{views.OLLAMA_BASE_URL}/api/tags",
        timeout_s=ollama_timeout_s,
        retries=ollama_retries,
    )
    if ok:
        models = (data or {}).get("models") if isinstance(data, dict) else None
        count = len(models) if isinstance(models, list) else 0
        names: list[str] = []
        if isinstance(models, list):
            for m in models:
                if isinstance(m, dict) and isinstance(m.get("name"), str):
                    names.append(m["name"])
        sample = ", ".join(names[:6])
        more = f" (+{len(names) - 6} more)" if len(names) > 6 else ""
        print(f"Ollama: OK @ {views.OLLAMA_BASE_URL} ({count} models){': ' + sample + more if sample else ''}")
    else:
        msg = err or "unreachable"
        hint = "macOS: brew services start ollama  (or run: ollama serve)"
        print(f"Ollama: FAILED @ {views.OLLAMA_BASE_URL} ({msg})")
        print(f"  Hint: {hint}")

    # A1111
    hc = views._a1111_health_check(timeout_s=2.5)
    status = hc.get("status")
    if hc.get("ok") is True:
        print(f"A1111: OK @ {views.A1111_BASE_URL}")
    else:
        auto = hc.get("autostart") if isinstance(hc.get("autostart"), dict) else {}
        started = auto.get("started")
        pid = auto.get("pid")
        log_file = auto.get("logFile")
        reason = auto.get("reason")
        err_msg = hc.get("error")
        extra = []
        if status:
            extra.append(f"status={status}")
        if started:
            extra.append(f"started pid={pid}")
        if reason and reason != "ok":
            extra.append(f"reason={reason}")
        if log_file:
            extra.append(f"log={log_file}")
        extra_txt = f" ({', '.join([x for x in extra if x])})" if extra else ""
        print(f"A1111: FAILED @ {views.A1111_BASE_URL} ({err_msg or 'unreachable'}){extra_txt}")

    print("=== End startup checks ===\n")


class AppConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "app"

    def ready(self) -> None:
        if not _should_print_startup_diagnostics():
            return

        # Run in a background thread to avoid slowing startup.
        from threading import Thread

        Thread(target=_print_startup_diagnostics, daemon=True).start()
