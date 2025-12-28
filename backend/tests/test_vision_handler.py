"""Test suite for vision input handling."""

import io
import tempfile
from pathlib import Path

import pytest
from PIL import Image

from app.vision_handler import (
    SUPPORTED_FORMATS,
    VisionMetadata,
    VisionValidationError,
    cleanup_temp_images,
    save_temp_image,
    validate_image,
)


class TestImageValidation:
    """Tests for image validation."""

    def _create_test_image(
        self,
        width: int = 800,
        height: int = 600,
        format: str = "jpeg",
    ) -> bytes:
        """Create a test image in memory."""
        img = Image.new("RGB", (width, height), color="red")
        buf = io.BytesIO()
        img.save(buf, format=format.upper())
        return buf.getvalue()

    def test_valid_jpeg_image(self):
        """Test validation of valid JPEG image."""
        image_bytes = self._create_test_image(800, 600, "jpeg")
        mime_type, width, height = validate_image(image_bytes, "test.jpg")
        
        assert mime_type == "image/jpeg"
        assert width == 800
        assert height == 600

    def test_valid_png_image(self):
        """Test validation of valid PNG image."""
        image_bytes = self._create_test_image(1024, 768, "png")
        mime_type, width, height = validate_image(image_bytes, "test.png")
        
        assert mime_type == "image/png"
        assert width == 1024
        assert height == 768

    def test_valid_webp_image(self):
        """Test validation of valid WebP image."""
        image_bytes = self._create_test_image(640, 480, "webp")
        mime_type, width, height = validate_image(image_bytes, "test.webp")
        
        assert mime_type == "image/webp"
        assert width == 640
        assert height == 480

    def test_empty_image(self):
        """Test rejection of empty image."""
        with pytest.raises(VisionValidationError, match="Empty image"):
            validate_image(b"", "test.jpg")

    def test_image_too_large(self):
        """Test rejection of image exceeding size limit."""
        # Create an image that's too large in bytes
        with pytest.raises(VisionValidationError, match="Image too large"):
            # Simulate large image data
            validate_image(b"x" * (6 * 1024 * 1024), "test.jpg")

    def test_unsupported_format(self):
        """Test rejection of unsupported image format."""
        # Create a BMP image (not supported)
        img = Image.new("RGB", (100, 100), color="blue")
        buf = io.BytesIO()
        img.save(buf, format="BMP")
        image_bytes = buf.getvalue()
        
        with pytest.raises(VisionValidationError, match="Unsupported format"):
            validate_image(image_bytes, "test.bmp")

    def test_unsupported_extension(self):
        """Test rejection of unsupported file extension."""
        image_bytes = self._create_test_image()
        
        # TIFF is detected as image/tiff MIME type, so validation catches MIME type first
        with pytest.raises(VisionValidationError, match="Unsupported format|Unsupported extension"):
            validate_image(image_bytes, "test.tiff")

    def test_image_too_small(self):
        """Test rejection of image that's too small."""
        image_bytes = self._create_test_image(5, 5)
        
        with pytest.raises(VisionValidationError, match="Image too small"):
            validate_image(image_bytes, "test.jpg")

    def test_image_too_large_dimensions(self):
        """Test rejection of image with dimensions too large."""
        image_bytes = self._create_test_image(5000, 5000)
        
        with pytest.raises(VisionValidationError, match="Image too large"):
            validate_image(image_bytes, "test.jpg")

    def test_minimum_valid_dimensions(self):
        """Test acceptance of minimum valid dimensions."""
        image_bytes = self._create_test_image(10, 10)
        mime_type, width, height = validate_image(image_bytes, "test.jpg")
        
        assert width == 10
        assert height == 10

    def test_maximum_valid_dimensions(self):
        """Test acceptance of maximum valid dimensions."""
        image_bytes = self._create_test_image(4096, 4096)
        mime_type, width, height = validate_image(image_bytes, "test.jpg")
        
        assert width == 4096
        assert height == 4096


class TestImageSaving:
    """Tests for temporary image saving."""

    def test_save_temp_image(self):
        """Test saving image to temp directory."""
        image_bytes = b"fake image data"
        temp_path = save_temp_image(image_bytes, "test.jpg")
        
        try:
            assert temp_path.exists()
            assert temp_path.read_bytes() == image_bytes
        finally:
            if temp_path.exists():
                temp_path.unlink()

    def test_sanitize_filename(self):
        """Test that filenames are sanitized."""
        image_bytes = b"fake image data"
        temp_path = save_temp_image(image_bytes, "../../../etc/passwd")
        
        try:
            # Should save safely without path traversal
            assert temp_path.exists()
            assert ".." not in temp_path.name
        finally:
            if temp_path.exists():
                temp_path.unlink()

    def test_fallback_filename(self):
        """Test fallback filename when none provided."""
        image_bytes = b"fake image data"
        temp_path = save_temp_image(image_bytes, "")
        
        try:
            assert temp_path.exists()
            assert temp_path.name == "image.jpg"
        finally:
            if temp_path.exists():
                temp_path.unlink()


class TestVisionMetadata:
    """Tests for vision metadata."""

    def test_to_dict(self):
        """Test conversion to dict."""
        metadata = VisionMetadata(
            model="llava:7b",
            image_count=1,
            image_width=1920,
            image_height=1080,
            image_format="image/jpeg",
        )
        
        d = metadata.to_dict()
        assert d["model"] == "llava:7b"
        assert d["image_count"] == 1
        assert d["image_width"] == 1920
        assert d["image_height"] == 1080
        assert d["image_format"] == "image/jpeg"

    def test_multiple_images_metadata(self):
        """Test metadata with multiple images."""
        metadata = VisionMetadata(
            model="bakllava:latest",
            image_count=3,
            image_width=800,
            image_height=600,
            image_format="image/png",
        )
        
        assert metadata.image_count == 3
        d = metadata.to_dict()
        assert d["image_count"] == 3


class TestCleanup:
    """Tests for temporary file cleanup."""

    def test_cleanup_old_images(self):
        """Test cleanup of old temporary images."""
        # This is a basic test that cleanup doesn't crash
        # Actual cleanup behavior depends on file modification times
        deleted = cleanup_temp_images(older_than_hours=0)
        assert isinstance(deleted, int)
        assert deleted >= 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
