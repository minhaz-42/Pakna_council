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
MAX_IMAGE_SIZE_MB = 5
MAX_IMAGE_SIZE_BYTES = MAX_IMAGE_SIZE_MB * 1024 * 1024
SUPPORTED_FORMATS = {"image/jpeg", "image/png", "image/webp"}
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
VISION_MODELS = ["llava:7b", "llava:13b", "bakllava:latest", "moondream2:latest"]
TEMP_IMAGES_DIR = Path(tempfile.gettempdir()) / "pakna_vision_uploads"


class VisionValidationError(Exception):
    """Raised when image validation fails."""
    pass


def _ensure_temp_dir() -> Path:
    """Create temporary image directory if needed."""
    TEMP_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    return TEMP_IMAGES_DIR


def validate_image(image_bytes: bytes, filename: str = "image") -> tuple[str, int, int]:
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
    mime_type, _ = mimetypes.guess_type(filename)
    if not mime_type or mime_type not in SUPPORTED_FORMATS:
        raise VisionValidationError(
            f"Unsupported format: {mime_type}. "
            f"Supported: {', '.join(SUPPORTED_FORMATS)}"
        )
    
    # Validate file extension
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise VisionValidationError(f"Unsupported extension: {ext}")
    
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
