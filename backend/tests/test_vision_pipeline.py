"""Tests for the computer vision pipeline.

These tests exercise optional vision/video functionality.
In CI (and in minimal installs), OpenCV/NumPy may be intentionally absent.
When those optional dependencies are not installed, skip this module.
"""

import pytest
from pathlib import Path
import tempfile


cv2 = pytest.importorskip("cv2", reason="Vision tests require OpenCV (optional dependency)")
np = pytest.importorskip("numpy", reason="Vision tests require NumPy (optional dependency)")

vision_pipeline = pytest.importorskip(
    "app.vision_pipeline",
    reason="Vision pipeline is optional and may not be installed in CI",
)
video_generation = pytest.importorskip(
    "app.video_generation",
    reason="Video generation helpers are optional and may not be installed in CI",
)

FrameExtractor = vision_pipeline.FrameExtractor
MotionDetector = vision_pipeline.MotionDetector
SceneClassifier = vision_pipeline.SceneClassifier
VideoAnalyzer = vision_pipeline.VideoAnalyzer
serialize_analysis = vision_pipeline.serialize_analysis
VideoGenerationPipeline = video_generation.VideoGenerationPipeline
build_multicam_grid_frames_annotated = getattr(video_generation, "build_multicam_grid_frames_annotated", None)


@pytest.fixture
def sample_frames():
    """Generate sample test frames."""
    height, width = 480, 640
    frames = []
    
    # Generate synthetic frames with changing content
    for i in range(10):
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        
        # Add color gradient
        for y in range(height):
            intensity = int(255 * (y / height) * (i / 10))
            frame[y, :] = [intensity, intensity // 2, 255 - intensity]
        
        # Add moving rectangle (simulates motion)
        x_pos = int(100 + i * 20)
        cv2.rectangle(frame, (x_pos, 200), (x_pos + 100, 300), (0, 255, 0), -1)
        
        frames.append(frame)
    
    return frames


class TestFrameExtractor:
    def test_frame_count_respects_duration(self, tmp_path):
        """Test that frame extraction respects max_duration."""
        # Create a simple test video
        video_path = tmp_path / "test.mp4"
        
        # Use synthetic frames to create video
        height, width = 480, 640
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        writer = cv2.VideoWriter(str(video_path), fourcc, 30.0, (width, height))
        
        # Write 150 frames (5 seconds at 30 fps)
        for i in range(150):
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            frame[:] = [i % 256, (i * 2) % 256, (i * 3) % 256]
            writer.write(frame)
        
        writer.release()
        
        # Extract with max_duration=2 seconds
        frames, fps = FrameExtractor.from_file(
            str(video_path),
            target_fps=15,
            max_duration=2.0,
        )
        
        # At 15 fps for 2 seconds, should have ~30 frames
        assert len(frames) <= 30 + 5  # Allow small margin
        assert fps == 15.0

    def test_frame_extraction_returns_numpy_arrays(self, sample_frames):
        """Test that extracted frames are numpy arrays."""
        assert all(isinstance(f, np.ndarray) for f in sample_frames)
        assert all(f.shape == (480, 640, 3) for f in sample_frames)


class TestMotionDetector:
    def test_motion_detection_between_different_frames(self, sample_frames):
        """Test that motion is detected when frames differ."""
        frame1 = sample_frames[0]
        frame2 = sample_frames[5]
        
        motion_detected, magnitude = MotionDetector.detect(frame1, frame2)
        
        assert motion_detected is True
        assert 0 <= magnitude <= 1
        assert magnitude > 0.1  # Should have significant motion

    def test_no_motion_in_identical_frames(self, sample_frames):
        """Test that no motion is detected in identical frames."""
        frame = sample_frames[0]
        
        motion_detected, magnitude = MotionDetector.detect(frame, frame)
        
        assert motion_detected is False
        assert magnitude < 0.05  # Should be very small


class TestSceneClassifier:
    def test_scene_classification_returns_valid_type(self, sample_frames):
        """Test that scene classification returns a valid scene type."""
        for frame in sample_frames:
            scene, features = SceneClassifier.classify(frame)
            
            assert scene in SceneClassifier.SCENE_TYPES
            assert isinstance(features, dict)
            assert "brightness" in features
            assert "edge_density" in features

    def test_features_contain_histograms(self, sample_frames):
        """Test that features include color histograms."""
        frame = sample_frames[0]
        scene, features = SceneClassifier.classify(frame)
        
        assert "hue_hist" in features
        assert "saturation_hist" in features
        assert "value_hist" in features


class TestVideoAnalyzer:
    def test_analyzer_initialization(self):
        """Test that analyzer initializes without YOLO."""
        analyzer = VideoAnalyzer(use_yolo=False)
        assert analyzer.use_yolo is False
        assert analyzer.detector is None

    def test_analysis_without_yolo(self, sample_frames):
        """Test complete analysis pipeline without YOLO."""
        analyzer = VideoAnalyzer(use_yolo=False)
        result = analyzer.analyze(sample_frames, fps=15.0)
        
        assert result.frame_count == len(sample_frames)
        assert result.fps == 15.0
        assert isinstance(result.duration, str)
        assert "s" in result.duration
        assert result.motion is True or result.motion is False
        assert len(result.frames) == len(sample_frames)

    def test_analysis_with_yolo_if_available(self, sample_frames):
        """Test analysis with YOLO if available."""
        try:
            from ultralytics import YOLO
            analyzer = VideoAnalyzer(use_yolo=True)
            result = analyzer.analyze(sample_frames, fps=15.0)
            
            assert result.frame_count == len(sample_frames)
            # Objects may or may not be detected in synthetic frames
            assert isinstance(result.objects, list)
        except ImportError:
            pytest.skip("YOLO not installed")

    def test_serialize_analysis(self, sample_frames):
        """Test serialization of analysis result."""
        analyzer = VideoAnalyzer(use_yolo=False)
        result = analyzer.analyze(sample_frames, fps=15.0)
        serialized = serialize_analysis(result)
        
        assert "duration" in serialized
        assert "fps" in serialized
        assert "frame_count" in serialized
        assert "objects" in serialized
        assert "motion" in serialized


class TestVideoGenerationPipeline:
    def test_pipeline_initialization(self):
        """Test that generator initializes."""
        generator = VideoGenerationPipeline()
        assert generator is not None

    def test_output_video_creation(self, sample_frames):
        """Test that output video is created."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "output.mp4"
            
            analyzer = VideoAnalyzer(use_yolo=False)
            result = analyzer.analyze(sample_frames, fps=15.0)
            
            generator = VideoGenerationPipeline()
            output = generator.generate(
                sample_frames,
                result,
                str(output_path),
                fps=15.0,
                annotate=False,
                apply_smoothing=False,
                apply_interpolation=False,
            )
            
            assert Path(output).exists()
            assert Path(output).stat().st_size > 0

    def test_video_generation_with_options(self, sample_frames):
        """Test video generation with different options."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "output_annotated.mp4"
            
            analyzer = VideoAnalyzer(use_yolo=False)
            result = analyzer.analyze(sample_frames, fps=15.0)
            
            generator = VideoGenerationPipeline()
            output = generator.generate(
                sample_frames,
                result,
                str(output_path),
                fps=15.0,
                annotate=True,
                apply_smoothing=True,
                apply_interpolation=False,
            )
            
            assert Path(output).exists()


class TestEndToEndPipeline:
    def test_complete_pipeline(self, sample_frames):
        """Test complete vision pipeline from frames to output."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "output.mp4"
            
            # Analysis
            analyzer = VideoAnalyzer(use_yolo=False)
            result = analyzer.analyze(sample_frames, fps=15.0)
            
            # Verification
            assert result.frame_count == len(sample_frames)
            assert isinstance(result.objects, list)
            assert isinstance(result.motion, bool)
            
            # Generation
            generator = VideoGenerationPipeline()
            video_path = generator.generate(
                sample_frames,
                result,
                str(output_path),
                fps=15.0,
                annotate=True,
            )
            
            # Verification
            assert Path(video_path).exists()
            assert Path(video_path).stat().st_size > 0


class TestMulticamHelpers:
    def test_build_multicam_grid_frames_annotated(self, sample_frames):
        if build_multicam_grid_frames_annotated is None:
            pytest.skip("Multicam helper not available")

        analyzer = VideoAnalyzer(use_yolo=False)
        res_a = analyzer.analyze(sample_frames, fps=15.0)
        res_b = analyzer.analyze(list(reversed(sample_frames)), fps=15.0)

        streams = [sample_frames, list(reversed(sample_frames))]
        out = build_multicam_grid_frames_annotated(streams, [res_a, res_b], tile_size=(160, 120))

        assert len(out) == len(sample_frames)
        assert isinstance(out[0], np.ndarray)
        assert out[0].shape == (120, 320, 3)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
