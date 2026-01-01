"""Vision input handling for image-based reasoning.

Validates image uploads, manages temporary storage, and handles vision-capable model streaming.
Supports Ollama vision models (llava, bakllava, moondream).
"""

import base64
import logging
import mimetypes
import os
import tempfile
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Configuration
# Used by /api/vision/upload/. Keep this reasonably high so phone photos work.
MAX_IMAGE_SIZE_MB = 50
MAX_IMAGE_SIZE_BYTES = MAX_IMAGE_SIZE_MB * 1024 * 1024
SUPPORTED_FORMATS = {"image/jpeg", "image/png", "image/webp"}
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
VISION_MODELS = ["llava:7b", "llava:13b", "bakllava:latest", "moondream2:latest"]
TEMP_IMAGES_DIR = Path(tempfile.gettempdir()) / "pakna_vision_uploads"


class VisionValidationError(Exception):
    """Raised when image validation fails."""
    pass


def normalize_uploaded_image(
    image_bytes: bytes,
    filename: str = "image",
    content_type_hint: str | None = None,
) -> tuple[bytes, str, str | None]:
    """Normalize uploads into a supported format.

    Currently:
    - Best-effort converts HEIC/HEIF -> JPEG (common on iPhones).

    Returns:
        (normalized_bytes, normalized_filename, normalized_content_type_hint)
    """
    hint = (content_type_hint or "").strip().lower()
    ext = Path(filename).suffix.lower()

    is_heic = ext in {".heic", ".heif"} or hint in {
        "image/heic",
        "image/heif",
        "image/heif-sequence",
        "image/heic-sequence",
    }

    # Always try to open with PIL so we can normalize orientation and downscale
    # large phone photos to fit our supported bounds.
    try:
        from PIL import Image, ImageOps
        from io import BytesIO
    except Exception:
        # No PIL: we can only special-case HEIC (if supported) below; otherwise return original bytes.
        if not is_heic:
            return image_bytes, filename, content_type_hint
        Image = None  # type: ignore
        ImageOps = None  # type: ignore
        BytesIO = None  # type: ignore

    # Register HEIC support if needed.
    if is_heic:
        try:
            import pillow_heif  # type: ignore

            pillow_heif.register_heif_opener()
        except Exception:
            raise VisionValidationError(
                "HEIC images are not supported yet on this server. "
                "Please convert to JPG/PNG and retry. "
                "(Optional server fix: install pillow-heif)"
            )

    # If PIL is available, normalize orientation + downscale if needed.
    if "Image" in locals() and Image is not None:  # type: ignore
        try:
            img = Image.open(BytesIO(image_bytes))
            # Fix iPhone/EXIF orientation.
            img = ImageOps.exif_transpose(img)

            w, h = img.size
            max_dim = 4096
            if w > max_dim or h > max_dim:
                scale = min(max_dim / float(w), max_dim / float(h))
                nw = max(1, int(round(w * scale)))
                nh = max(1, int(round(h * scale)))
                try:
                    resample = Image.Resampling.LANCZOS  # Pillow>=9
                except Exception:
                    resample = Image.LANCZOS
                img = img.resize((nw, nh), resample=resample)

            # Decide output type.
            # - HEIC -> JPEG
            # - PNG with alpha -> PNG
            # - Otherwise JPEG (smaller, universally supported)
            out = BytesIO()
            has_alpha = img.mode in {"RGBA", "LA"} or (img.mode == "P" and "transparency" in img.info)

            if (not is_heic) and ext == ".png" and has_alpha:
                img.save(out, format="PNG", optimize=True)
                new_name = str(Path(filename).with_suffix(".png").name or "image.png")
                return out.getvalue(), new_name, "image/png"

            # JPEG path
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.save(out, format="JPEG", quality=90, optimize=True)
            new_name = str(Path(filename).with_suffix(".jpg").name or "image.jpg")
            return out.getvalue(), new_name, "image/jpeg"
        except VisionValidationError:
            raise
        except Exception as e:
            # If normalization fails for non-HEIC, fall back to original bytes and let validate_image
            # handle the error message.
            if not is_heic:
                logger.info(f"Vision upload: normalization failed; falling back to original bytes ({e})")
                return image_bytes, filename, content_type_hint
            raise VisionValidationError(f"Failed to decode HEIC image: {str(e)}")

    return image_bytes, filename, content_type_hint


def _ensure_temp_dir() -> Path:
    """Create temporary image directory if needed."""
    TEMP_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    return TEMP_IMAGES_DIR


def validate_image(image_bytes: bytes, filename: str = "image", content_type_hint: str | None = None) -> tuple[str, int, int]:
    """Validate image format, size, and type.
    
    Args:
        image_bytes: Raw image file bytes
        filename: Original filename for format detection
        
    Returns:
        Tuple of (mime_type, width, height) if valid
        
    Raises:
        VisionValidationError: If validation fails
    """
    if not image_bytes:
        raise VisionValidationError("Empty image")
    
    if len(image_bytes) > MAX_IMAGE_SIZE_BYTES:
        raise VisionValidationError(
            f"Image too large: {len(image_bytes) / 1024 / 1024:.1f}MB "
            f"(max {MAX_IMAGE_SIZE_MB}MB)"
        )
    
    # Detect MIME type
    # Prefer browser-provided content type (more reliable than filename).
    hint = (content_type_hint or "").strip().lower()
    # Normalize common aliases
    if hint == "image/jpg":
        hint = "image/jpeg"
    if hint == "image/pjpeg":
        hint = "image/jpeg"
    mime_type, _ = mimetypes.guess_type(filename)
    mime = (mime_type or "").strip().lower()
    # Only trust the hint if it looks like a real image type. Browsers/proxies
    # sometimes send application/octet-stream for perfectly valid images.
    hint_is_image = hint.startswith("image/") and hint not in {"image/octet-stream"}
    hint_is_generic = hint in {"application/octet-stream", "binary/octet-stream"}
    chosen = (hint if (hint_is_image and not hint_is_generic) else "") or mime

    if not chosen:
        raise VisionValidationError(
            "Could not detect image type. Please upload a .jpg, .png, or .webp file."
        )

    if chosen not in SUPPORTED_FORMATS:
        # Common iPhone format; many server environments don't support decoding it.
        if "heic" in chosen or Path(filename).suffix.lower() == ".heic":
            raise VisionValidationError(
                "HEIC images are not supported yet. Please convert to JPG/PNG and retry."
            )
        raise VisionValidationError(
            f"Unsupported format: {chosen}. "
            f"(content_type={hint or 'unknown'}, filename_guess={mime or 'unknown'}) "
            f"Supported: {', '.join(sorted(SUPPORTED_FORMATS))}"
        )

    mime_type = chosen
    
    # Extension checks are best-effort: browsers sometimes upload with missing or generic names.
    ext = Path(filename).suffix.lower()
    if ext == ".heic":
        raise VisionValidationError("HEIC images are not supported yet. Please convert to JPG/PNG and retry.")
    if ext and ext not in SUPPORTED_EXTENSIONS:
        # If the mime type is already validated, don't hard-fail on the extension.
        logger.info(f"Vision upload: unusual extension {ext} for mime {mime_type}; allowing based on content type")
    
    # Try to get image dimensions (basic validation via PIL)
    try:
        from PIL import Image
        from io import BytesIO
        
        img = Image.open(BytesIO(image_bytes))
        width, height = img.size
        if width < 10 or height < 10:
            raise VisionValidationError(
                f"Image too small: {width}x{height} (min 10x10)"
            )
        if width > 4096 or height > 4096:
            raise VisionValidationError(
                f"Image too large: {width}x{height} (max 4096x4096)"
            )
        
        return mime_type, width, height
    except ImportError:
        logger.warning("PIL not available; skipping detailed image validation")
        return mime_type, 0, 0
    except Exception as e:
        raise VisionValidationError(f"Invalid image file: {str(e)}")


def save_temp_image(image_bytes: bytes, filename: str) -> Path:
    """Save image to temporary directory.
    
    Args:
        image_bytes: Raw image bytes
        filename: Original filename
        
    Returns:
        Path to saved temporary file
        
    Raises:
        VisionValidationError: If save fails
    """
    try:
        _ensure_temp_dir()
        
        # Sanitize filename
        safe_name = Path(filename).name
        if not safe_name:
            safe_name = "image.jpg"
        
        temp_path = TEMP_IMAGES_DIR / safe_name
        temp_path.write_bytes(image_bytes)
        
        logger.info(f"Saved vision image: {temp_path} ({len(image_bytes) / 1024:.1f}KB)")
        return temp_path
    except Exception as e:
        raise VisionValidationError(f"Failed to save image: {str(e)}")


def cleanup_temp_images(older_than_hours: int = 1) -> int:
    """Clean up old temporary images.
    
    Args:
        older_than_hours: Delete images older than this many hours
        
    Returns:
        Number of files deleted
    """
    if not TEMP_IMAGES_DIR.exists():
        return 0
    
    import time
    now = time.time()
    threshold = now - (older_than_hours * 3600)
    deleted = 0
    
    for filepath in TEMP_IMAGES_DIR.glob("*"):
        if filepath.stat().st_mtime < threshold:
            try:
                filepath.unlink()
                deleted += 1
                logger.debug(f"Cleaned up: {filepath}")
            except Exception as e:
                logger.warning(f"Failed to delete {filepath}: {e}")
    
    return deleted


def build_vision_prompt(image_description: str, user_question: str) -> str:
    """Build a structured prompt for vision reasoning.
    
    Args:
        image_description: Description of what to see/analyze in image
        user_question: The user's specific question
        
    Returns:
        Formatted prompt for vision model
    """
    return f"""You are a vision-based reasoning assistant.

IMAGE ANALYSIS:
{image_description}

USER QUESTION:
{user_question}

Provide a clear, factual answer based on the image analysis and the user's question."""


def encode_image_to_base64(image_path: Path) -> str:
    """Encode image file to base64 for API transmission.
    
    Args:
        image_path: Path to image file
        
    Returns:
        Base64-encoded image string
    """
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


class VisionMetadata:
    """Metadata about a vision inference operation."""
    
    def __init__(
        self,
        model: str,
        image_count: int,
        image_width: int,
        image_height: int,
        image_format: str,
    ):
        self.model = model
        self.image_count = image_count
        self.image_width = image_width
        self.image_height = image_height
        self.image_format = image_format
    
    def to_dict(self) -> dict:
        """Convert to JSON-serializable dict for SSE."""
        return {
            "model": self.model,
            "image_count": self.image_count,
            "image_width": self.image_width,
            "image_height": self.image_height,
            "image_format": self.image_format,
        }


def log_vision_operation(
    operation: str,
    details: dict,
    logger_instance: logging.Logger = logger,
) -> None:
    """Log a vision operation for auditing.
    
    Args:
        operation: Type of operation (upload, inference, fallback, error)
        details: Operation details (model, image count, error, etc.)
        logger_instance: Logger to use
    """
    logger_instance.info(
        f"VISION_{operation.upper()} | {details}",
        extra={"vision_details": details},
    )
