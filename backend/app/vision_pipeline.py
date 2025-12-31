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
from typing import Dict, List, Tuple, Optional, Iterable, Any
from dataclasses import dataclass
import tempfile
import logging
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

logger = logging.getLogger(__name__)

try:
    from ultralytics import YOLO
    YOLO_AVAILABLE = True
except ImportError:
    YOLO_AVAILABLE = False
    logger.warning("YOLOv8 not installed. Install with: pip install ultralytics")

try:
    from deepface import DeepFace
    DEEPFACE_AVAILABLE = True
except ImportError:
    DEEPFACE_AVAILABLE = False
    logger.warning("DeepFace not installed. Install with: pip install deepface")


@dataclass
class FrameAnalysis:
    """Analysis result for a single frame."""
    frame_number: int
    timestamp: float
    objects: List[Dict]  # [{"class": "person", "confidence": 0.95, "box": [x1,y1,x2,y2]}]
    faces: List[Dict]  # [{"emotion": "happy", "confidence": 0.82, "box": [x1,y1,x2,y2]}]
    motion_detected: bool
    motion_magnitude: float  # 0-1 normalized
    scene_features: Dict  # HSV histogram, color info, etc.


class EmotionDetector:
    """Face + emotion detection via DeepFace (optional dependency)."""

    def __init__(self, detector_backend: str = "opencv"):
        if not DEEPFACE_AVAILABLE:
            raise ImportError("DeepFace is not installed")
        self.detector_backend = detector_backend

    def detect(self, frame_bgr: np.ndarray) -> List[Dict]:
        if frame_bgr is None or frame_bgr.size == 0:
            return []

        h, w = frame_bgr.shape[:2]
        try:
            frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        except Exception:
            frame_rgb = frame_bgr

        # DeepFace returns a dict for single-face, list[dict] for multi-face.
        try:
            res = DeepFace.analyze(
                img_path=frame_rgb,
                actions=["emotion"],
                enforce_detection=False,
                detector_backend=self.detector_backend,
            )
        except Exception as e:
            logger.debug(f"DeepFace analyze failed: {e}")
            return []

        items = res if isinstance(res, list) else [res]
        out: List[Dict] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            region = it.get("region") or {}
            try:
                x = int(region.get("x", 0) or 0)
                y = int(region.get("y", 0) or 0)
                rw = int(region.get("w", 0) or 0)
                rh = int(region.get("h", 0) or 0)
            except Exception:
                x, y, rw, rh = 0, 0, 0, 0

            if rw <= 0 or rh <= 0:
                continue

            x1 = max(0, min(w - 1, x))
            y1 = max(0, min(h - 1, y))
            x2 = max(0, min(w - 1, x + rw))
            y2 = max(0, min(h - 1, y + rh))
            if x2 <= x1 or y2 <= y1:
                continue

            dominant = (it.get("dominant_emotion") or "").strip().lower()
            scores = it.get("emotion") or {}

            conf = 0.0
            try:
                if dominant and isinstance(scores, dict):
                    raw = float(scores.get(dominant, 0.0) or 0.0)
                    # DeepFace often returns 0..100 scores
                    conf = raw / 100.0 if raw > 1.0 else raw
            except Exception:
                conf = 0.0

            out.append({
                "emotion": dominant or "unknown",
                "confidence": float(conf),
                "box": [int(x1), int(y1), int(x2), int(y2)],
            })

        return out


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
    meta: Dict[str, Any]


def _chunked(items: List[np.ndarray], chunk_size: int) -> Iterable[Tuple[int, List[np.ndarray]]]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be > 0")
    for start in range(0, len(items), chunk_size):
        yield start, items[start : start + chunk_size]


def _box_iou(a: List[int], b: List[int]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b

    inter_x1 = max(ax1, bx1)
    inter_y1 = max(ay1, by1)
    inter_x2 = min(ax2, bx2)
    inter_y2 = min(ay2, by2)

    inter_w = max(0, inter_x2 - inter_x1)
    inter_h = max(0, inter_y2 - inter_y1)
    inter_area = inter_w * inter_h
    if inter_area == 0:
        return 0.0

    a_area = max(0, (ax2 - ax1)) * max(0, (ay2 - ay1))
    b_area = max(0, (bx2 - bx1)) * max(0, (by2 - by1))
    denom = float(a_area + b_area - inter_area)
    return float(inter_area / denom) if denom > 0 else 0.0


def _nms_fuse_detections(
    detections: List[Dict],
    iou_threshold: float = 0.55,
) -> List[Dict]:
    """Fuse detections from multiple models via class-wise NMS.

    Keeps the highest-confidence box when IoU exceeds threshold.
    """
    if not detections:
        return []

    by_class: Dict[str, List[Dict]] = {}
    for det in detections:
        cls = det.get("class")
        if not cls:
            continue
        by_class.setdefault(cls, []).append(det)

    fused: List[Dict] = []
    for cls, items in by_class.items():
        # Sort by confidence (desc)
        items_sorted = sorted(items, key=lambda d: float(d.get("confidence", 0.0)), reverse=True)
        kept: List[Dict] = []
        for det in items_sorted:
            box = det.get("box")
            if not box or len(box) != 4:
                continue
            should_keep = True
            for prev in kept:
                prev_box = prev.get("box")
                if prev_box and _box_iou(box, prev_box) >= iou_threshold:
                    should_keep = False
                    break
            if should_keep:
                kept.append(det)
        fused.extend(kept)

    # Return in a stable order (confidence desc, then class)
    return sorted(fused, key=lambda d: (float(d.get("confidence", 0.0)), str(d.get("class", ""))), reverse=True)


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

    def detect_batch(
        self,
        frames: List[np.ndarray],
        conf: float = 0.5,
        batch_size: int = 16,
    ) -> List[List[Dict]]:
        """Run detection over many frames efficiently.

        Returns a list with one detection-list per input frame.
        """
        if not frames:
            return []
        if batch_size <= 0:
            batch_size = 16

        output: List[List[Dict]] = [[] for _ in range(len(frames))]
        for start, chunk in _chunked(frames, batch_size):
            # Ultralytics supports list/np input; results length == len(chunk)
            results = self.model(chunk, conf=conf, verbose=False)
            for offset, result in enumerate(results):
                detections: List[Dict] = []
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
                output[start + offset] = detections
        return output


class YOLOCouncilDetector:
    """Run multiple YOLO models in parallel and fuse results."""

    def __init__(
        self,
        model_names: List[str],
        max_workers: Optional[int] = None,
    ):
        if not YOLO_AVAILABLE:
            raise ImportError("YOLOv8 not installed")

        # Attempt to load all models; keep only those that successfully load.
        # Important: if a model name looks like a remote/registry alias and isn't
        # present on disk, Ultralytics may try to download it. On locked-down or
        # offline machines this can appear to “hang”.
        loaded: List[YOLOObjectDetector] = []
        for name in model_names:
            try:
                p = Path(str(name))
                if ("/" in str(name) or str(name).endswith(".pt")) and not p.exists():
                    logger.warning(f"Council: skipping missing local model file: {name}")
                    continue
                loaded.append(YOLOObjectDetector(name))
            except Exception as e:
                logger.warning(f"Council: failed to load YOLO model {name}: {e}")

        if not loaded:
            raise RuntimeError("Council: no YOLO models could be loaded")

        self.detectors = loaded
        self.model_names = [d.model_name for d in loaded]
        self.max_workers = max_workers

    def detect_batch(
        self,
        frames: List[np.ndarray],
        conf: float = 0.5,
        batch_size: int = 16,
        iou_threshold: float = 0.55,
    ) -> Tuple[List[List[Dict]], Dict[str, Any]]:
        if not frames:
            return [], {"models": self.model_names, "fusion": "nms"}

        workers = self.max_workers
        if workers is None:
            # Be conservative: multiple PyTorch models + OpenCV can saturate CPU.
            workers = min(len(self.detectors), max(1, (os.cpu_count() or 2) // 2))

        per_model: Dict[str, List[List[Dict]]] = {}
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = {
                ex.submit(det.detect_batch, frames, conf, batch_size): det.model_name
                for det in self.detectors
            }
            for fut in as_completed(futures):
                name = futures[fut]
                per_model[name] = fut.result()

        fused: List[List[Dict]] = []
        votes_per_model: Dict[str, int] = {name: 0 for name in self.model_names}
        fused_total = 0
        per_model_total_detections: Dict[str, int] = {name: 0 for name in self.model_names}

        # Precompute per-model detection counts (helpful for UI/debugging).
        for model_name in self.model_names:
            dets = per_model.get(model_name, [])
            try:
                per_model_total_detections[model_name] = int(sum(len(x or []) for x in dets))
            except Exception:
                per_model_total_detections[model_name] = 0

        for idx in range(len(frames)):
            all_dets: List[Dict] = []
            for model_name in self.model_names:
                all_dets.extend(per_model.get(model_name, [[]] * len(frames))[idx])
            fused_frame = _nms_fuse_detections(all_dets, iou_threshold=iou_threshold)
            fused.append(fused_frame)

            # Voting: a model votes for a fused detection if it produced a matching
            # detection of the same class with IoU >= iou_threshold.
            for det in fused_frame:
                det_cls = det.get("class")
                det_box = det.get("box")
                if not det_cls or not det_box or len(det_box) != 4:
                    continue

                for model_name in self.model_names:
                    model_dets = per_model.get(model_name, [[]] * len(frames))[idx] or []
                    voted = False
                    for md in model_dets:
                        if md.get("class") != det_cls:
                            continue
                        mbox = md.get("box")
                        if not mbox or len(mbox) != 4:
                            continue
                        if _box_iou(det_box, mbox) >= float(iou_threshold):
                            voted = True
                            break
                    if voted:
                        votes_per_model[model_name] = int(votes_per_model.get(model_name, 0)) + 1

            fused_total += len(fused_frame)

        max_votes = 0
        winners: List[str] = []
        if votes_per_model:
            max_votes = max(int(v) for v in votes_per_model.values())
            winners = [k for k, v in votes_per_model.items() if int(v) == int(max_votes) and int(max_votes) > 0]

        meta = {
            "models": self.model_names,
            "fusion": "nms",
            "iou_threshold": float(iou_threshold),
            "votes": {
                "per_model": dict(votes_per_model),
                "winner": (winners[0] if winners else None),
                "winners": winners,
                "max_votes": int(max_votes),
                "total_fused_detections": int(fused_total),
                "total_detections_per_model": dict(per_model_total_detections),
                "method": "same_class_iou>=iou_threshold",
            },
        }
        return fused, meta

    def detect(
        self,
        frame: np.ndarray,
        conf: float = 0.5,
        iou_threshold: float = 0.55,
    ) -> List[Dict]:
        """Single-frame detect for compatibility with VideoAnalyzer fallback paths."""
        workers = self.max_workers
        if workers is None:
            workers = min(len(self.detectors), max(1, (os.cpu_count() or 2) // 2))

        per_model: Dict[str, List[Dict]] = {}
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = {
                ex.submit(det.detect, frame, conf): det.model_name
                for det in self.detectors
            }
            for fut in as_completed(futures):
                name = futures[fut]
                per_model[name] = fut.result()

        all_dets: List[Dict] = []
        for model_name in self.model_names:
            all_dets.extend(per_model.get(model_name, []))
        return _nms_fuse_detections(all_dets, iou_threshold=float(iou_threshold))


class VideoAnalyzer:
    """Main video analysis pipeline."""

    def __init__(
        self,
        use_yolo: bool = True,
        yolo_model: str = "yolov8n.pt",
        enable_council: bool = False,
        council_models: Optional[List[str]] = None,
        council_iou_threshold: float = 0.55,
        yolo_batch_size: int = 16,
        enable_emotion: bool = False,
    ):
        """
        Initialize analyzer.
        
        Args:
            use_yolo: Enable YOLO object detection
            yolo_model: YOLOv8 model name
        """
        self.use_yolo = use_yolo and YOLO_AVAILABLE
        self.detector = None
        self.enable_council = bool(enable_council)
        self.council_models = council_models or []
        self.council_iou_threshold = float(council_iou_threshold)
        self.yolo_batch_size = int(yolo_batch_size) if yolo_batch_size else 16
        self.motion_detector = MotionDetector()
        self.scene_classifier = SceneClassifier()

        self.enable_emotion = bool(enable_emotion)
        self.emotion_detector: Optional[EmotionDetector] = None
        self._emotion_meta: Dict[str, Any] = {
            "enabled": bool(enable_emotion),
            "available": bool(DEEPFACE_AVAILABLE),
        }

        if self.enable_emotion:
            try:
                self.emotion_detector = EmotionDetector(detector_backend="opencv")
            except Exception as e:
                # Keep the pipeline running if dependency is missing; surface error in meta.
                self.emotion_detector = None
                self.enable_emotion = False
                self._emotion_meta = {
                    "enabled": False,
                    "available": bool(DEEPFACE_AVAILABLE),
                    "error": str(e),
                }

        self._detector_meta: Dict[str, Any] = {"mode": "none"}

        if self.use_yolo:
            try:
                if self.enable_council:
                    models = list(self.council_models)
                    if not models:
                        # Default: use only locally available weights to avoid auto-download.
                        backend_dir = Path(__file__).resolve().parents[1]
                        candidates = [
                            backend_dir / "yolov8n.pt",
                            backend_dir / "yolov8s.pt",
                            backend_dir / "yolov8m.pt",
                            backend_dir / "yolov8l.pt",
                            backend_dir / "yolov8x.pt",
                        ]
                        models = [str(p) for p in candidates if p.exists()]
                        if not models:
                            # Fallback: single-model nano weight name (may download; keep as last resort).
                            models = ["yolov8n.pt"]
                    self.detector = YOLOCouncilDetector(models)
                    self._detector_meta = {"mode": "council"}
                else:
                    self.detector = YOLOObjectDetector(yolo_model)
                    self._detector_meta = {"mode": "single", "model": yolo_model}
            except Exception as e:
                logger.warning(f"Failed to load YOLO: {e}")
                self.use_yolo = False
                self.detector = None
                self._detector_meta = {"mode": "none", "error": str(e)}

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

        frame_analyses: List[FrameAnalysis] = []
        all_objects = {}
        motion_count = 0
        scene_types = {}

        emotion_counts: Dict[str, int] = {}
        emotion_conf_sum: Dict[str, float] = {}
        faces_total = 0

        # Emotion detection can be expensive; sample a few times per second.
        # No new UI knob: stride is derived from FPS.
        emotion_stride = max(1, int(round(float(fps) / 3.0)))

        # Precompute object detections for all frames (much faster than per-frame calls).
        batch_detections: Optional[List[List[Dict]]] = None
        detector_meta: Dict[str, Any] = dict(self._detector_meta)
        if self.use_yolo and self.detector:
            try:
                if isinstance(self.detector, YOLOCouncilDetector):
                    batch_detections, council_meta = self.detector.detect_batch(
                        frames,
                        conf=0.5,
                        batch_size=self.yolo_batch_size,
                        iou_threshold=self.council_iou_threshold,
                    )
                    detector_meta.update(council_meta)
                else:
                    # YOLOObjectDetector
                    batch_detections = self.detector.detect_batch(
                        frames,
                        conf=0.5,
                        batch_size=self.yolo_batch_size,
                    )
            except Exception as e:
                logger.warning(f"Batch detection failed, falling back to per-frame: {e}")
                batch_detections = None
                detector_meta["batch_error"] = str(e)

        # Analyze each frame
        for i, frame in enumerate(frames):
            if progress_callback:
                progress_callback(i, len(frames))

            # Object detection
            objects = []
            if self.use_yolo and self.detector:
                if batch_detections is not None and i < len(batch_detections):
                    objects = batch_detections[i]
                else:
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

            # Face emotion detection (optional)
            faces: List[Dict] = []
            if self.enable_emotion and self.emotion_detector and (i % emotion_stride == 0):
                faces = self.emotion_detector.detect(frame)
                for f in faces:
                    emo = str(f.get("emotion", "unknown") or "unknown").strip().lower() or "unknown"
                    emotion_counts[emo] = emotion_counts.get(emo, 0) + 1
                    try:
                        emotion_conf_sum[emo] = emotion_conf_sum.get(emo, 0.0) + float(f.get("confidence", 0.0) or 0.0)
                    except Exception:
                        pass
                faces_total += len(faces)

            # Store frame analysis
            frame_analyses.append(FrameAnalysis(
                frame_number=i,
                timestamp=i / fps,
                objects=objects,
                faces=faces,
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

        dominant_emotion = None
        if emotion_counts:
            dominant_emotion = max(emotion_counts, key=emotion_counts.get)
            activity = activity + f" Dominant emotion: {dominant_emotion}."

        confidence_scores = {
            "object_detection": 0.95 if self.use_yolo else 0.0,
            "motion_detection": 0.85 if motion_detected else 0.9,
            "scene_classification": 0.75,
            "emotion_detection": 0.8 if faces_total > 0 else (0.0 if self.enable_emotion else 0.0),
        }

        meta = {
            "detector": detector_meta,
            "yolo_enabled": bool(self.use_yolo),
            "council_enabled": bool(self.enable_council),
            "emotion": {
                **dict(self._emotion_meta),
                "stride": int(emotion_stride),
                "faces_total": int(faces_total),
                "dominant": dominant_emotion,
                "distribution": dict(emotion_counts),
                "avg_confidence": {
                    k: (float(emotion_conf_sum.get(k, 0.0)) / float(emotion_counts.get(k, 1)))
                    for k in emotion_counts.keys()
                },
            },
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
            meta=meta,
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
        "meta": result.meta,
        "frames_count": len(result.frames),
    }
