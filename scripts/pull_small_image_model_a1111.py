#!/usr/bin/env python3
"""Pull a small(ish) high-quality image model (<10GB) for Automatic1111.

Recommended: SDXL Base 1.0 checkpoint (~6-7GB) + optional SDXL-Lightning LoRA (<1GB).

This script downloads from official Hugging Face repos and places files into:
  <A1111_WEBUI_DIR>/models/Stable-diffusion/
  <A1111_WEBUI_DIR>/models/Lora/

It tries to find the webui directory via env var `PAKNA_A1111_WEBUI_DIR`.

Usage:
  python scripts/pull_small_image_model_a1111.py --sdxl
  python scripts/pull_small_image_model_a1111.py --sdxl --lightning 4

If a repo is gated (token needed), set `HF_TOKEN`.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def _ensure_hf():
    try:
        from huggingface_hub import hf_hub_download  # type: ignore

        return hf_hub_download
    except Exception:
        print(
            "huggingface_hub is not installed. Install it with:\n\n"
            "  pip install -r backend/requirements.txt\n",
            file=sys.stderr,
        )
        raise


def _a1111_dir() -> Path:
    p = (os.environ.get("PAKNA_A1111_WEBUI_DIR") or "").strip()
    if not p:
        raise SystemExit(
            "PAKNA_A1111_WEBUI_DIR is not set.\n"
            "Set it to your stable-diffusion-webui folder, e.g.:\n\n"
            "  export PAKNA_A1111_WEBUI_DIR=~/stable-diffusion-webui\n"
        )
    d = Path(p).expanduser().resolve()
    if not d.exists():
        raise SystemExit(f"PAKNA_A1111_WEBUI_DIR does not exist: {d}")
    return d


def _download(repo: str, filename: str, dest: Path) -> None:
    hf_hub_download = _ensure_hf()
    token = os.environ.get("HF_TOKEN") or None
    dest.parent.mkdir(parents=True, exist_ok=True)

    print(f"[download] {repo}:{filename} -> {dest}")
    hf_hub_download(
        repo_id=repo,
        filename=filename,
        local_dir=str(dest.parent),
        local_dir_use_symlinks=False,
        token=token,
    )

    # hf_hub_download writes into local_dir with the same filename
    got = dest.parent / filename
    if not got.exists():
        raise RuntimeError(f"Download did not create expected file: {got}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sdxl", action="store_true", help="Download SDXL Base 1.0 checkpoint")
    ap.add_argument(
        "--lightning",
        type=int,
        choices=[2, 4, 8],
        default=0,
        help="Optional: download SDXL-Lightning LoRA (2/4/8 steps) for faster generation",
    )

    args = ap.parse_args()
    if not args.sdxl and not args.lightning:
        ap.print_help()
        return 2

    webui = _a1111_dir()
    sd_dir = webui / "models" / "Stable-diffusion"
    lora_dir = webui / "models" / "Lora"

    if args.sdxl:
        # Official StabilityAI SDXL checkpoint.
        _download(
            "stabilityai/stable-diffusion-xl-base-1.0",
            "sd_xl_base_1.0.safetensors",
            sd_dir / "sd_xl_base_1.0.safetensors",
        )

    if args.lightning:
        step = int(args.lightning)
        # Official ByteDance SDXL-Lightning LoRA.
        _download(
            "ByteDance/SDXL-Lightning",
            f"sdxl_lightning_{step}step_lora.safetensors",
            lora_dir / f"sdxl_lightning_{step}step_lora.safetensors",
        )

    print("Done. Restart A1111 (or refresh models) to see the new checkpoint/LoRA.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
