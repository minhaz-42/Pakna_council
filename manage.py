#!/usr/bin/env python
"""Convenience wrapper to run the Django backend from the repo root.

This delegates to backend/manage.py so you can run:
  python manage.py runserver
from the repository root.
"""

from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path


def main() -> None:
    root_dir = Path(__file__).resolve().parent
    backend_dir = root_dir / "backend"
    backend_manage = backend_dir / "manage.py"

    if not backend_manage.exists():
        raise SystemExit(f"Expected Django manage.py at: {backend_manage}")

    sys.path.insert(0, str(backend_dir))
    os.chdir(str(backend_dir))
    runpy.run_path(str(backend_manage), run_name="__main__")


if __name__ == "__main__":
    main()
