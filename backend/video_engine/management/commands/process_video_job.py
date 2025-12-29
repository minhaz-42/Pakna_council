from django.core.management.base import BaseCommand

from video_engine.tasks import video_pipeline


class Command(BaseCommand):
    help = "Process a VideoJob synchronously (for debugging)."

    def add_arguments(self, parser):
        parser.add_argument("job_id", type=str, help="UUID of the VideoJob to process")

    def handle(self, *args, **options):
        job_id = options["job_id"]
        self.stdout.write(f"Processing VideoJob {job_id} synchronously")
        try:
            # Fallback synchronous frames pipeline for debugging (without Celery).
            from video_engine.models import VideoJob
            from video_engine.tasks import publish_event
            from django.conf import settings
            from pathlib import Path
            import time

            j = VideoJob.objects.filter(id=job_id).first()
            if not j:
                self.stderr.write(self.style.ERROR("Job not found"))
                return

            j.status = "running"
            j.save(update_fields=["status"])
            publish_event(job_id, "start", {"message": "synchronous debug run"})

            params = j.params or {}
            fps = int(params.get("fps", 16))
            duration = int(params.get("duration", 8))
            resolution = params.get("resolution", "720p")
            size = (1280, 720) if resolution == "720p" else (640, 480)
            frames = max(1, min(300, fps * duration))

            try:
                from PIL import Image, ImageDraw, ImageFont
                font = ImageFont.load_default()
            except Exception:
                Image = None
                font = None

            media_root = Path(getattr(settings, "MEDIA_ROOT", Path("media")))
            out_dir = media_root / "videos" / str(job_id)
            out_dir.mkdir(parents=True, exist_ok=True)

            for i in range(frames):
                pct = int((i / max(1, frames - 1)) * 100)
                if Image is None:
                    # create placeholder file
                    (out_dir / f"frame_{i:04d}.png").write_text(f"frame {i}")
                else:
                    img = Image.new("RGB", size, color=(30, 30 + (i * 3) % 200, 60 + (i * 5) % 180))
                    draw = ImageDraw.Draw(img)
                    text = f"{(j.prompt or '')[:120]}\nFrame {i+1}/{frames} ({pct}%)"
                    try:
                        tw, th = draw.textsize(text, font=font)
                        draw.multiline_text(((size[0]-tw)/2, (size[1]-th)/2), text, fill=(255,255,255), font=font, align="center")
                    except Exception:
                        draw.text((20, 20), text, fill=(255,255,255))
                    img.save(out_dir / f"frame_{i:04d}.png")

                publish_event(job_id, "progress", {"percent": pct, "message": f"rendering frames ({i+1}/{frames})"})
                time.sleep(0.05)

            # Stitch frames using ffmpeg if available
            import subprocess
            out_mp4 = out_dir / "output.mp4"
            try:
                subprocess.run([
                    "ffmpeg",
                    "-y",
                    "-framerate",
                    str(fps),
                    "-i",
                    str(out_dir / "frame_%04d.png"),
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    str(out_mp4),
                ], check=True)
            except Exception as exc:
                publish_event(job_id, "error", {"message": f"ffmpeg failed: {exc}", "recoverable": False})
                self.stderr.write(self.style.ERROR(f"ffmpeg failed: {exc}"))
                return

            # Update job and publish complete
            result_url = f"{getattr(settings, 'MEDIA_URL', '/media/')}videos/{job_id}/output.mp4"
            j.result_url = result_url
            j.status = "complete"
            j.save(update_fields=["result_url", "status"])
            publish_event(job_id, "complete", {"result_url": result_url})
            self.stdout.write(self.style.SUCCESS("Processing complete"))
        except Exception as exc:
            self.stderr.write(self.style.ERROR(f"Processing failed: {exc}"))
