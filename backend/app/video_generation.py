"""
Video generation module using CNN-guided frame synthesis.
- Uses CNN outputs (objects, motion) to guide video generation
- Supports frame reconstruction and interpolation
- Maintains object consistency and motion across frames
"""

import cv2
import numpy as np
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import logging
import os
import shutil
import subprocess
import tempfile

logger = logging.getLogger(__name__)

try:
    from PIL import Image, ImageDraw, ImageFont
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


class FrameGuideGenerator:
    """Generate guidance masks/prompts from CNN analysis."""

    @staticmethod
    def create_object_mask(
        frame_shape: Tuple[int, int, int],
        detections: List[Dict],
    ) -> np.ndarray:
        """
        Create object presence mask from detections.
        
        Args:
            frame_shape: (height, width, channels)
            detections: List of detection dicts with 'box' and 'class'
            
        Returns:
            Binary mask highlighting detected objects
        """
        h, w = frame_shape[:2]
        mask = np.zeros((h, w), dtype=np.uint8)

        for det in detections:
            x1, y1, x2, y2 = det["box"]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            mask[y1:y2, x1:x2] = 255

        return mask

    @staticmethod
    def create_motion_guidance(
        prev_frame: np.ndarray,
        curr_frame: np.ndarray,
        motion_magnitude: float,
    ) -> np.ndarray:
        """
        Create motion guidance from frame difference.
        
        Args:
            prev_frame: Previous frame
            curr_frame: Current frame
            motion_magnitude: Motion magnitude (0-1)
            
        Returns:
            Motion guidance map
        """
        gray_prev = cv2.cvtColor(prev_frame, cv2.COLOR_BGR2GRAY)
        gray_curr = cv2.cvtColor(curr_frame, cv2.COLOR_BGR2GRAY)

        diff = cv2.absdiff(gray_prev, gray_curr)
        blurred = cv2.GaussianBlur(diff, (15, 15), 0)
        
        # Normalize
        guidance = (blurred.astype(float) / 255.0) * motion_magnitude * 2
        guidance = np.clip(guidance, 0, 1)

        return guidance


class VideoFrameGenerator:
    """Generate video frames with CNN guidance."""

    @staticmethod
    def interpolate_frames(
        frame1: np.ndarray,
        frame2: np.ndarray,
        num_intermediate: int = 2,
    ) -> List[np.ndarray]:
        """
        Generate intermediate frames via linear interpolation.
        
        Args:
            frame1: Start frame
            frame2: End frame
            num_intermediate: Number of frames to generate between
            
        Returns:
            List of interpolated frames (excluding start/end)
        """
        frames = []
        frame1_f = frame1.astype(float)
        frame2_f = frame2.astype(float)

        for i in range(1, num_intermediate + 1):
            alpha = i / (num_intermediate + 1)
            interpolated = (
                (1 - alpha) * frame1_f + alpha * frame2_f
            ).astype(np.uint8)
            frames.append(interpolated)

        return frames

    @staticmethod
    def apply_object_consistency(
        frame: np.ndarray,
        prev_frame: np.ndarray,
        object_mask: np.ndarray,
        alpha: float = 0.1,
    ) -> np.ndarray:
        """
        Apply light blending with previous frame in object regions.
        
        Args:
            frame: Current frame
            prev_frame: Previous frame
            object_mask: Mask of object regions
            alpha: Blending factor
            
        Returns:
            Frame with consistency applied
        """
        mask_normalized = object_mask.astype(float) / 255.0
        mask_3ch = np.stack([mask_normalized] * 3, axis=2)

        blended = (
            (1 - alpha * mask_3ch) * frame.astype(float) +
            alpha * mask_3ch * prev_frame.astype(float)
        ).astype(np.uint8)

        return blended

    @staticmethod
    def smooth_motion(
        frames: List[np.ndarray],
        window_size: int = 3,
    ) -> List[np.ndarray]:
        """
        Smooth motion across frames via temporal filtering.
        
        Args:
            frames: List of frames
            window_size: Smoothing window
            
        Returns:
            Motion-smoothed frames
        """
        if len(frames) < window_size:
            return frames

        smoothed = []
        half_window = window_size // 2

        for i in range(len(frames)):
            start = max(0, i - half_window)
            end = min(len(frames), i + half_window + 1)
            
            window = [f.astype(float) for f in frames[start:end]]
            averaged = np.mean(window, axis=0).astype(np.uint8)
            smoothed.append(averaged)

        return smoothed


class VideoConstructor:
    """Construct output video from analysis and guidance."""

    @staticmethod
    def build_output_video(
        frames: List[np.ndarray],
        output_path: str,
        fps: float = 15.0,
        apply_interpolation: bool = False,
        apply_smoothing: bool = False,
    ) -> str:
        """
        Write frames to output video file.
        
        Args:
            frames: List of frames
            output_path: Output file path
            fps: Output FPS
            apply_interpolation: Enable frame interpolation
            apply_smoothing: Enable motion smoothing
            
        Returns:
            Path to output video
        """
        if not frames:
            raise ValueError("No frames to write")

        # Optionally apply smoothing
        working_frames = frames
        if apply_smoothing:
            working_frames = VideoFrameGenerator.smooth_motion(working_frames)

        # Optionally interpolate
        if apply_interpolation:
            interpolated_frames = []
            for i in range(len(working_frames) - 1):
                interpolated_frames.append(working_frames[i])
                inter = VideoFrameGenerator.interpolate_frames(
                    working_frames[i],
                    working_frames[i + 1],
                    num_intermediate=1,
                )
                interpolated_frames.extend(inter)
            interpolated_frames.append(working_frames[-1])
            working_frames = interpolated_frames

        output_path = str(output_path)

        # Prefer ffmpeg to generate a browser-friendly H.264 MP4.
        # OpenCV on macOS often writes MP4 using MPEG-4 Part 2 (mp4v), which is less
        # reliable across browsers.
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            try:
                with tempfile.TemporaryDirectory() as tmpdir:
                    pattern = os.path.join(tmpdir, "frame_%06d.png")
                    for i, frame in enumerate(working_frames):
                        cv2.imwrite(os.path.join(tmpdir, f"frame_{i:06d}.png"), frame)

                    tmp_out = output_path + ".tmp.mp4"

                    # Ensure dimensions are even for yuv420p.
                    vf = "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p"

                    transcode_attempts = [
                        [
                            ffmpeg,
                            "-y",
                            "-hide_banner",
                            "-loglevel",
                            "error",
                            "-framerate",
                            str(float(fps)),
                            "-start_number",
                            "0",
                            "-i",
                            pattern,
                            "-an",
                            "-vf",
                            vf,
                            "-c:v",
                            "h264_videotoolbox",
                            "-movflags",
                            "+faststart",
                            tmp_out,
                        ],
                        [
                            ffmpeg,
                            "-y",
                            "-hide_banner",
                            "-loglevel",
                            "error",
                            "-framerate",
                            str(float(fps)),
                            "-start_number",
                            "0",
                            "-i",
                            pattern,
                            "-an",
                            "-vf",
                            vf,
                            "-c:v",
                            "libx264",
                            "-pix_fmt",
                            "yuv420p",
                            "-movflags",
                            "+faststart",
                            tmp_out,
                        ],
                    ]

                    for cmd in transcode_attempts:
                        result = subprocess.run(
                            cmd,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            text=True,
                            check=False,
                        )
                        if result.returncode == 0 and os.path.exists(tmp_out) and os.path.getsize(tmp_out) > 0:
                            os.replace(tmp_out, output_path)
                            logger.info(f"Video written (H.264) to {output_path}")
                            return output_path
                        else:
                            logger.warning(
                                "ffmpeg encode failed (code=%s): %s",
                                result.returncode,
                                (result.stderr or "").strip()[:1000],
                            )

                    # Cleanup temp output if it exists but wasn't used
                    try:
                        if os.path.exists(tmp_out):
                            os.remove(tmp_out)
                    except Exception:
                        pass
            except Exception as e:
                logger.warning(f"ffmpeg video encoding failed, falling back to OpenCV: {e}")

        # Create video writer
        h, w = working_frames[0].shape[:2]
        # OpenCV on macOS often writes MP4 using MPEG-4 Part 2 (mp4v), which can be
        # unreliable in some browsers. We'll write a temporary mp4v file, then transcode
        # to H.264 (avc1) via ffmpeg when available.
        raw_path = output_path + ".raw.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(raw_path, fourcc, fps, (w, h))

        if not writer.isOpened():
            raise RuntimeError("Failed to open video writer")

        for frame in working_frames:
            writer.write(frame)

        writer.release()

        # If we got here, ffmpeg either wasn't available or failed; keep OpenCV output.

        # Fallback: keep the mp4v file
        os.replace(raw_path, output_path)
        logger.info(f"Video written (mp4v) to {output_path}")

        return output_path

    @staticmethod
    def add_frame_annotations(
        frame: np.ndarray,
        detections: List[Dict],
        faces: Optional[List[Dict]] = None,
        scene_info: str = "",
        motion_magnitude: float = 0.0,
    ) -> np.ndarray:
        """Add bounding boxes and annotations to frame."""
        annotated = frame.copy()
        h, w = frame.shape[:2]

        # Draw bounding boxes
        for det in detections:
            x1, y1, x2, y2 = det["box"]
            confidence = det["confidence"]
            class_name = det["class"]

            cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 255, 0), 2)

            label = f"{class_name} {confidence:.2f}"
            label_size = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)[0]
            cv2.rectangle(
                annotated,
                (x1, y1 - label_size[1] - 4),
                (x1 + label_size[0], y1),
                (0, 255, 0),
                -1,
            )
            cv2.putText(
                annotated,
                label,
                (x1, y1 - 2),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 0, 0),
                1,
            )

        # Draw face emotion boxes
        for face in (faces or []):
            box = face.get("box")
            if not box or len(box) != 4:
                continue
            x1, y1, x2, y2 = box
            x1, y1 = int(x1), int(y1)
            x2, y2 = int(x2), int(y2)
            x1, y1 = max(0, min(w - 1, x1)), max(0, min(h - 1, y1))
            x2, y2 = max(0, min(w - 1, x2)), max(0, min(h - 1, y2))
            if x2 <= x1 or y2 <= y1:
                continue

            emotion = str(face.get("emotion", "") or "").strip() or "emotion"
            try:
                conf = float(face.get("confidence", 0.0) or 0.0)
            except Exception:
                conf = 0.0

            # Blue-ish box for faces
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (255, 180, 0), 2)

            label = f"{emotion} {conf:.2f}" if conf > 0 else emotion
            label_size = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)[0]
            cv2.rectangle(
                annotated,
                (x1, max(0, y1 - label_size[1] - 4)),
                (x1 + label_size[0], y1),
                (255, 180, 0),
                -1,
            )
            cv2.putText(
                annotated,
                label,
                (x1, y1 - 2),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 0, 0),
                1,
            )

        # Add motion indicator
        if motion_magnitude > 0.1:
            motion_bar_h = int(h * motion_magnitude)
            cv2.rectangle(
                annotated,
                (w - 20, h - motion_bar_h),
                (w - 5, h),
                (0, 0, 255),
                -1,
            )

        # Add scene info
        if scene_info:
            cv2.putText(
                annotated,
                f"Scene: {scene_info}",
                (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (255, 255, 255),
                2,
            )

        return annotated


def _grid_dims(n: int) -> tuple[int, int]:
    """Choose a compact grid for up to ~9 tiles."""
    if n <= 1:
        return 1, 1
    if n <= 2:
        return 1, 2
    if n <= 4:
        return 2, 2
    if n <= 6:
        return 2, 3
    return 3, 3


def build_multicam_grid_frames(
    streams: list[list[np.ndarray]],
    tile_size: tuple[int, int] = (320, 240),
) -> list[np.ndarray]:
    """Tile multiple frame streams into a single grid video.

    Streams are aligned by the shortest stream length.
    """
    if not streams or not all(streams):
        raise ValueError("No frames provided")

    n = len(streams)
    rows, cols = _grid_dims(n)
    tile_w, tile_h = int(tile_size[0]), int(tile_size[1])

    t = min(len(s) for s in streams)
    out: list[np.ndarray] = []
    for i in range(t):
        tiles: list[np.ndarray] = []
        for s in streams:
            frame = s[i]
            resized = cv2.resize(frame, (tile_w, tile_h), interpolation=cv2.INTER_AREA)
            tiles.append(resized)

        # Pad missing tiles with black
        while len(tiles) < rows * cols:
            tiles.append(np.zeros((tile_h, tile_w, 3), dtype=np.uint8))

        # Stitch rows
        row_imgs: list[np.ndarray] = []
        for r in range(rows):
            row_tiles = tiles[r * cols : (r + 1) * cols]
            row_imgs.append(np.concatenate(row_tiles, axis=1))

        out.append(np.concatenate(row_imgs, axis=0))
    return out


def _scale_detections(
    detections: List[Dict],
    scale_x: float,
    scale_y: float,
    max_w: int,
    max_h: int,
) -> List[Dict]:
    scaled: List[Dict] = []
    for det in detections or []:
        box = det.get("box")
        if not box or len(box) != 4:
            continue
        x1, y1, x2, y2 = box
        sx1 = int(round(float(x1) * scale_x))
        sy1 = int(round(float(y1) * scale_y))
        sx2 = int(round(float(x2) * scale_x))
        sy2 = int(round(float(y2) * scale_y))

        sx1 = max(0, min(max_w - 1, sx1))
        sy1 = max(0, min(max_h - 1, sy1))
        sx2 = max(0, min(max_w - 1, sx2))
        sy2 = max(0, min(max_h - 1, sy2))
        if sx2 <= sx1 or sy2 <= sy1:
            continue

        scaled.append({
            "class": det.get("class", ""),
            "confidence": float(det.get("confidence", 0.0)),
            "box": [sx1, sy1, sx2, sy2],
        })
    return scaled


def _scale_faces(
    faces: List[Dict],
    scale_x: float,
    scale_y: float,
    max_w: int,
    max_h: int,
) -> List[Dict]:
    scaled: List[Dict] = []
    for f in faces or []:
        box = f.get("box")
        if not box or len(box) != 4:
            continue
        x1, y1, x2, y2 = box
        sx1 = int(round(float(x1) * scale_x))
        sy1 = int(round(float(y1) * scale_y))
        sx2 = int(round(float(x2) * scale_x))
        sy2 = int(round(float(y2) * scale_y))

        sx1 = max(0, min(max_w - 1, sx1))
        sy1 = max(0, min(max_h - 1, sy1))
        sx2 = max(0, min(max_w - 1, sx2))
        sy2 = max(0, min(max_h - 1, sy2))
        if sx2 <= sx1 or sy2 <= sy1:
            continue

        scaled.append({
            "emotion": str(f.get("emotion", "") or "").strip() or "unknown",
            "confidence": float(f.get("confidence", 0.0) or 0.0),
            "box": [sx1, sy1, sx2, sy2],
        })
    return scaled


def build_multicam_grid_frames_annotated(
    streams: list[list[np.ndarray]],
    per_camera_results: list,
    tile_size: tuple[int, int] = (320, 240),
    show_camera_labels: bool = True,
    camera_labels: Optional[list] = None,
) -> list[np.ndarray]:
    """Tile multiple frame streams into a single grid video with annotations.

    Expects per_camera_results[i].frames[j].objects to exist.
    Boxes are scaled to the resized tile.
    """
    if not streams or not all(streams):
        raise ValueError("No frames provided")

    if len(streams) != len(per_camera_results):
        raise ValueError("streams and per_camera_results must match in length")

    if camera_labels is not None and len(camera_labels) != len(streams):
        raise ValueError("camera_labels must match streams length")

    n = len(streams)
    rows, cols = _grid_dims(n)
    tile_w, tile_h = int(tile_size[0]), int(tile_size[1])

    t = min(len(s) for s in streams)
    out: list[np.ndarray] = []
    for frame_idx in range(t):
        tiles: list[np.ndarray] = []
        for cam_idx, stream in enumerate(streams):
            frame = stream[frame_idx]
            src_h, src_w = frame.shape[:2]
            resized = cv2.resize(frame, (tile_w, tile_h), interpolation=cv2.INTER_AREA)

            dets: List[Dict] = []
            faces: List[Dict] = []
            motion_mag: float = 0.0
            scene_info: str = ""
            try:
                analysis = per_camera_results[cam_idx]
                if frame_idx < len(getattr(analysis, "frames", [])):
                    fa = analysis.frames[frame_idx]
                    dets = getattr(fa, "objects", []) or []
                    faces = getattr(fa, "faces", []) or []
                    motion_mag = float(getattr(fa, "motion_magnitude", 0.0) or 0.0)
                scene_info = str(getattr(analysis, "dominant_scene", ""))
            except Exception:
                pass

            scaled = _scale_detections(
                dets,
                scale_x=(tile_w / float(src_w)) if src_w else 1.0,
                scale_y=(tile_h / float(src_h)) if src_h else 1.0,
                max_w=tile_w,
                max_h=tile_h,
            )

            scaled_faces = _scale_faces(
                faces,
                scale_x=(tile_w / float(src_w)) if src_w else 1.0,
                scale_y=(tile_h / float(src_h)) if src_h else 1.0,
                max_w=tile_w,
                max_h=tile_h,
            )

            annotated = VideoConstructor.add_frame_annotations(
                resized,
                scaled,
                faces=scaled_faces,
                scene_info=scene_info,
                motion_magnitude=motion_mag,
            )

            if show_camera_labels:
                cam_label = camera_labels[cam_idx] if camera_labels is not None else cam_idx
                label = f"Cam {cam_label}"
                # Black outline for readability
                cv2.putText(
                    annotated,
                    label,
                    (8, tile_h - 10),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (0, 0, 0),
                    3,
                )
                cv2.putText(
                    annotated,
                    label,
                    (8, tile_h - 10),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (255, 255, 255),
                    1,
                )
            tiles.append(annotated)

        while len(tiles) < rows * cols:
            tiles.append(np.zeros((tile_h, tile_w, 3), dtype=np.uint8))

        row_imgs: list[np.ndarray] = []
        for r in range(rows):
            row_tiles = tiles[r * cols : (r + 1) * cols]
            row_imgs.append(np.concatenate(row_tiles, axis=1))
        out.append(np.concatenate(row_imgs, axis=0))

    return out


class VideoGenerationPipeline:
    """Complete video generation pipeline from analysis."""

    def __init__(self):
        self.frame_generator = VideoFrameGenerator()
        self.frame_guide = FrameGuideGenerator()
        self.constructor = VideoConstructor()

    def generate(
        self,
        frames: List[np.ndarray],
        analysis_result,
        output_path: str,
        fps: float = 15.0,
        annotate: bool = True,
        apply_interpolation: bool = False,
        apply_smoothing: bool = True,
        progress_callback=None,
    ) -> str:
        """
        Generate output video with CNN guidance.
        
        Args:
            frames: Original frames
            analysis_result: VideoAnalysisResult from CNN analysis
            output_path: Path for output video
            fps: Output FPS
            annotate: Add bounding boxes and info
            apply_interpolation: Interpolate frames
            apply_smoothing: Smooth motion
            progress_callback: Optional progress callback
            
        Returns:
            Path to generated video
        """
        output_frames = []

        for i, frame in enumerate(frames):
            if progress_callback:
                progress_callback(i, len(frames))

            # Get analysis for this frame
            if i < len(analysis_result.frames):
                frame_analysis = analysis_result.frames[i]
                detections = frame_analysis.objects
                faces = getattr(frame_analysis, "faces", []) or []
                scene_info = frame_analysis.scene_features.get(
                    "scene", analysis_result.dominant_scene
                )
            else:
                detections = []
                faces = []
                scene_info = analysis_result.dominant_scene

            # Apply object consistency if motion detected
            if annotate:
                output_frame = self.constructor.add_frame_annotations(
                    frame,
                    detections,
                    faces=faces,
                    scene_info=scene_info,
                    motion_magnitude=frame_analysis.motion_magnitude if i < len(analysis_result.frames) else 0.0,
                )
            else:
                output_frame = frame

            output_frames.append(output_frame)

        # Build output video
        output_path = self.constructor.build_output_video(
            output_frames,
            output_path,
            fps=fps,
            apply_interpolation=apply_interpolation,
            apply_smoothing=apply_smoothing,
        )

        return output_path
