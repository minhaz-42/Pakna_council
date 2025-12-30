"""
Local computer vision pipeline for video analysis.
- Captures/reads video frames
- Analyzes with YOLO for object detection
- Performs motion detection and scene classification
- Generates output video with CNN guidance
"""

import cv2
import numpy as np
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass, asdict
import tempfile
import logging

logger = logging.getLogger(__name__)

try:
    from ultralytics import YOLO
    YOLO_AVAILABLE = True
except ImportError:
    YOLO_AVAILABLE = False
    logger.warning("YOLOv8 not installed. Install with: pip install ultralytics")


@dataclass
class FrameAnalysis:
    """Analysis result for a single frame."""
    frame_number: int
    timestamp: float
    objects: List[Dict]  # [{"class": "person", "confidence": 0.95, "box": [x1,y1,x2,y2]}]
    motion_detected: bool
    motion_magnitude: float  # 0-1 normalized
    scene_features: Dict  # HSV histogram, color info, etc.


@dataclass
class VideoAnalysisResult:
    """Complete analysis result for a video."""
    duration: str
    fps: float
    frame_count: int
    objects: List[str]  # unique object classes
    motion: bool
    motion_frames: int
    dominant_scene: str
    activity_summary: str
    frames: List[FrameAnalysis]
    confidence_scores: Dict[str, float]


class FrameExtractor:
    """Extract frames from video file or webcam."""

    @staticmethod
    def from_file(
        video_path: str,
        target_fps: float = 15.0,
        max_duration: float = 10.0,
    ) -> Tuple[List[np.ndarray], float]:
        """
        Extract frames from video file.
        
        Args:
            video_path: Path to video file
            target_fps: Target FPS for extraction
            max_duration: Maximum video duration in seconds
            
        Returns:
            (frames, actual_fps)
        """
        logger.info(f"Opening video file: {video_path}")
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            logger.error(f"Cannot open video: {video_path}")
            raise ValueError(f"Cannot open video: {video_path}")

        source_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        
        logger.info(f"Video properties: fps={source_fps}, total_frames={total_frames}, size={width}x{height}")
        
        # Calculate frame skip to achieve target FPS
        skip_frames = max(1, int(source_fps / target_fps))
        max_frames = int(max_duration * target_fps)
        
        logger.info(f"Extraction params: skip_frames={skip_frames}, max_frames={max_frames}")
        
        frames = []
        frame_count = 0
        extracted_count = 0
        read_attempts = 0

        while extracted_count < max_frames:
            ret, frame = cap.read()
            read_attempts += 1
            
            if not ret:
                logger.warning(f"Failed to read frame at position {frame_count}, read_attempts={read_attempts}")
                break

            if frame_count % skip_frames == 0:
                frames.append(frame)
                extracted_count += 1
                if extracted_count % 10 == 0:
                    logger.debug(f"Extracted frame {extracted_count}/{max_frames}")

            frame_count += 1

        cap.release()
        actual_fps = target_fps
        
        logger.info(f"Extraction complete: extracted {len(frames)} frames from {frame_count} total frames (read_attempts={read_attempts})")
        if len(frames) == 0:
            logger.error(f"WARNING: No frames were successfully extracted from {video_path}")
            # Check if file is readable at all
            if total_frames > 0:
                logger.error(f"File has {total_frames} frames but extraction failed - codec issue?")
        
        return frames, actual_fps

    @staticmethod
    def find_available_camera(max_index: int = 10) -> int:
        """
        Find the first available camera device.
        
        Args:
            max_index: Maximum camera index to check
            
        Returns:
            Index of first available camera
            
        Raises:
            ValueError: If no camera is available
        """
        for idx in range(max_index):
            try:
                cap = cv2.VideoCapture(idx)
                if cap.isOpened():
                    # Try to read a frame to confirm it's working
                    ret, _ = cap.read()
                    cap.release()
                    if ret:
                        logger.info(f"Found available camera at index {idx}")
                        return idx
                cap.release()
            except Exception as e:
                logger.debug(f"Camera index {idx} not available: {e}")
                continue
        
        logger.error(f"No available camera found (checked indices 0-{max_index-1})")
        raise ValueError(f"No available camera found. Check if camera is connected and not in use by another application.")

    @staticmethod
    def from_webcam(
        duration: float = 5.0,
        target_fps: float = 15.0,
        camera_index: int = -1,
    ) -> Tuple[List[np.ndarray], float]:
        """
        Capture frames from webcam.
        
        Args:
            duration: Capture duration in seconds
            target_fps: Target FPS
            camera_index: Camera device index (-1 to auto-detect)
            
        Returns:
            (frames, actual_fps)
        """
        import time
        
        # Auto-detect camera if not specified
        if camera_index < 0:
            camera_index = FrameExtractor.find_available_camera()
        
        cap = cv2.VideoCapture(camera_index)
        if not cap.isOpened():
            logger.error(f"Cannot open camera {camera_index}")
            raise ValueError(f"Cannot open camera {camera_index}")

        # Set camera properties
        cap.set(cv2.CAP_PROP_FPS, target_fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        
        # Warm up camera - read a few frames to initialize
        logger.info(f"Warming up camera {camera_index}...")
        warmup_success = False
        for attempt in range(5):
            ret, frame = cap.read()
            if ret:
                warmup_success = True
                logger.info(f"Camera warm-up successful on attempt {attempt + 1}")
                break
            time.sleep(0.1)
        
        if not warmup_success:
            cap.release()
            logger.error(f"Camera {camera_index} failed to warm up - device may be disconnected or not responding")
            raise ValueError(f"Camera {camera_index} is not responding. Check if device is connected and accessible.")
        
        source_fps = cap.get(cv2.CAP_PROP_FPS) or target_fps
        
        frames = []
        max_frames = int(duration * source_fps)
        
        logger.info(f"Webcam capture: duration={duration}s, source_fps={source_fps}, max_frames={max_frames}, camera_index={camera_index}")

        frame_attempts = 0
        consecutive_failures = 0
        
        while len(frames) < max_frames and consecutive_failures < 10:
            ret, frame = cap.read()
            frame_attempts += 1
            
            if not ret:
                consecutive_failures += 1
                logger.warning(f"Failed to read frame (attempt {frame_attempts}, consecutive failures: {consecutive_failures})")
                time.sleep(0.05)  # Brief pause before retry
                continue
            
            consecutive_failures = 0  # Reset on successful read
            frames.append(frame)
            if len(frames) % 10 == 0:
                logger.debug(f"Captured {len(frames)}/{max_frames} frames")

        cap.release()
        logger.info(f"Webcam capture complete: captured {len(frames)} frames in {frame_attempts} attempts")
        
        if len(frames) == 0:
            logger.error(f"Failed to capture any frames from camera {camera_index} after {frame_attempts} attempts")
        
        return frames, source_fps


class MotionDetector:
    """Detect motion between consecutive frames."""

    @staticmethod
    def detect(
        frame1: np.ndarray,
        frame2: np.ndarray,
        threshold: float = 5.0,
    ) -> Tuple[bool, float]:
        """
        Detect motion via frame differencing.
        
        Args:
            frame1: Previous frame
            frame2: Current frame
            threshold: Motion threshold (0-255)
            
        Returns:
            (motion_detected, motion_magnitude)
        """
        # Convert to grayscale
        gray1 = cv2.cvtColor(frame1, cv2.COLOR_BGR2GRAY)
        gray2 = cv2.cvtColor(frame2, cv2.COLOR_BGR2GRAY)

        # Compute absolute difference
        diff = cv2.absdiff(gray1, gray2)

        # Compute magnitude from the raw diff.
        # A plain mean is often too small when motion is localized (e.g., a moving object
        # that occupies a small fraction of the frame). To make the score more sensitive
        # to localized motion, compute the mean of the top 10% pixel differences.
        diff_flat = diff.reshape(-1)
        k = max(1, int(diff_flat.size * 0.10))
        topk = np.partition(diff_flat, diff_flat.size - k)[-k:]
        motion_magnitude = float(np.mean(topk) / 255.0)
        motion_detected = bool((motion_magnitude * 255.0) > threshold)

        return motion_detected, motion_magnitude


class SceneClassifier:
    """Classify scene type and extract features."""

    SCENE_TYPES = ["indoor", "outdoor", "closeup", "landscape", "unknown"]

    @staticmethod
    def classify(frame: np.ndarray) -> Tuple[str, Dict]:
        """
        Classify scene and extract features.
        
        Args:
            frame: Input frame
            
        Returns:
            (scene_type, features)
        """
        features = {}

        # Convert to HSV for color analysis
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        
        # Compute histogram
        hist_h = cv2.calcHist([hsv], [0], None, [10], [0, 180])
        hist_s = cv2.calcHist([hsv], [1], None, [10], [0, 256])
        hist_v = cv2.calcHist([hsv], [2], None, [10], [0, 256])

        features['hue_hist'] = hist_h.flatten().tolist()
        features['saturation_hist'] = hist_s.flatten().tolist()
        features['value_hist'] = hist_v.flatten().tolist()

        # Simple scene classification based on color
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        brightness = np.mean(gray) / 255.0
        
        # Detect edges to estimate detail/texture
        edges = cv2.Canny(gray, 100, 200)
        edge_density = np.sum(edges) / (edges.shape[0] * edges.shape[1] * 255)

        features['brightness'] = float(brightness)
        features['edge_density'] = float(edge_density)

        # Simple heuristic classification
        if brightness < 0.2:
            scene = "indoor"  # Low light typically indoor
        elif edge_density > 0.1:
            scene = "outdoor"  # High detail/edges
        elif frame.shape[0] / frame.shape[1] > 1.2:  # Tall aspect ratio
            scene = "closeup"
        else:
            scene = "landscape"

        return scene, features


class YOLOObjectDetector:
    """Detect objects using YOLOv8."""

    def __init__(self, model_name: str = "yolov8n.pt"):
        """
        Initialize YOLO detector.
        
        Args:
            model_name: YOLOv8 model (nano, small, medium, etc.)
        """
        if not YOLO_AVAILABLE:
            raise ImportError("YOLOv8 not installed")
        
        self.model = YOLO(model_name)
        self.model_name = model_name
        logger.info(f"Loaded YOLOv8 model: {model_name}")

    def detect(self, frame: np.ndarray, conf: float = 0.5) -> List[Dict]:
        """
        Detect objects in frame.
        
        Args:
            frame: Input frame
            conf: Confidence threshold
            
        Returns:
            List of detections: [{"class": str, "confidence": float, "box": [x1,y1,x2,y2]}]
        """
        results = self.model(frame, conf=conf, verbose=False)
        detections = []

        for result in results:
            if result.boxes is not None:
                for box in result.boxes:
                    class_id = int(box.cls)
                    class_name = self.model.names[class_id]
                    confidence = float(box.conf)
                    coords = box.xyxy[0].cpu().numpy().astype(int)

                    detections.append({
                        "class": class_name,
                        "confidence": float(confidence),
                        "box": coords.tolist(),
                    })

        return detections


class VideoAnalyzer:
    """Main video analysis pipeline."""

    def __init__(self, use_yolo: bool = True, yolo_model: str = "yolov8n.pt"):
        """
        Initialize analyzer.
        
        Args:
            use_yolo: Enable YOLO object detection
            yolo_model: YOLOv8 model name
        """
        self.use_yolo = use_yolo and YOLO_AVAILABLE
        self.detector = None
        self.motion_detector = MotionDetector()
        self.scene_classifier = SceneClassifier()

        if self.use_yolo:
            try:
                self.detector = YOLOObjectDetector(yolo_model)
            except Exception as e:
                logger.warning(f"Failed to load YOLO: {e}")
                self.use_yolo = False

    def analyze(
        self,
        frames: List[np.ndarray],
        fps: float = 15.0,
        progress_callback=None,
    ) -> VideoAnalysisResult:
        """
        Analyze video frames.
        
        Args:
            frames: List of frames
            fps: Frames per second
            progress_callback: Optional callback(step, total) for progress
            
        Returns:
            VideoAnalysisResult with complete analysis
        """
        if not frames:
            raise ValueError("No frames provided")

        frame_analyses = []
        all_objects = {}
        motion_count = 0
        scene_types = {}

        # Analyze each frame
        for i, frame in enumerate(frames):
            if progress_callback:
                progress_callback(i, len(frames))

            # Object detection
            objects = []
            if self.use_yolo and self.detector:
                objects = self.detector.detect(frame, conf=0.5)
                for obj in objects:
                    cls_name = obj["class"]
                    conf = obj["confidence"]
                    all_objects[cls_name] = max(all_objects.get(cls_name, 0), conf)

            # Motion detection
            motion_detected = False
            motion_magnitude = 0.0
            if i > 0:
                motion_detected, motion_magnitude = self.motion_detector.detect(
                    frames[i - 1], frame
                )
                if motion_detected:
                    motion_count += 1

            # Scene classification
            scene, scene_features = self.scene_classifier.classify(frame)
            scene_types[scene] = scene_types.get(scene, 0) + 1

            # Store frame analysis
            frame_analyses.append(FrameAnalysis(
                frame_number=i,
                timestamp=i / fps,
                objects=objects,
                motion_detected=motion_detected,
                motion_magnitude=motion_magnitude,
                scene_features=scene_features,
            ))

        # Aggregate results
        duration_seconds = len(frames) / fps
        duration_str = f"{duration_seconds:.1f}s"

        unique_objects = sorted(all_objects.keys())
        motion_detected = motion_count > 0
        dominant_scene = max(scene_types, key=scene_types.get) if scene_types else "unknown"

        # Generate activity summary
        scene_label = dominant_scene.replace("_", " ")
        if unique_objects:
            obj_list = ", ".join(unique_objects[:3])
            if len(unique_objects) > 3:
                obj_list += f" (+{len(unique_objects) - 3} more)"
            motion_part = (
                f"Motion detected in {motion_count}/{len(frames)} frames."
                if motion_detected
                else "No significant motion detected."
            )
            activity = f"{scene_label.capitalize()} scene with {obj_list}. {motion_part}"
        else:
            motion_part = (
                f"Motion detected in {motion_count}/{len(frames)} frames."
                if motion_detected
                else "No significant motion detected."
            )
            activity = f"{scene_label.capitalize()} scene. No objects detected. {motion_part}"

        confidence_scores = {
            "object_detection": 0.95 if self.use_yolo else 0.0,
            "motion_detection": 0.85 if motion_detected else 0.9,
            "scene_classification": 0.75,
        }

        return VideoAnalysisResult(
            duration=duration_str,
            fps=fps,
            frame_count=len(frames),
            objects=unique_objects,
            motion=motion_detected,
            motion_frames=motion_count,
            dominant_scene=dominant_scene,
            activity_summary=activity,
            frames=frame_analyses,
            confidence_scores=confidence_scores,
        )


def serialize_analysis(result: VideoAnalysisResult) -> Dict:
    """Convert analysis result to JSON-serializable dict."""
    return {
        "duration": result.duration,
        "fps": result.fps,
        "frame_count": result.frame_count,
        "objects": result.objects,
        "motion": result.motion,
        "motion_frames": result.motion_frames,
        "dominant_scene": result.dominant_scene,
        "activity_summary": result.activity_summary,
        "confidence_scores": result.confidence_scores,
        "frames_count": len(result.frames),
    }
