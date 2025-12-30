# Computer Vision Pipeline - Implementation Guide

## Overview

This document describes the local computer vision pipeline for video analysis and generation integrated into the Pakna Council project. The pipeline:

1. **Captures** 5–10 second videos from file upload or webcam
2. **Analyzes** frames using YOLOv8 (object detection), motion detection, and scene classification
3. **Generates** output videos with CNN-guided frame processing, interpolation, and annotation
4. **Streams** progress to the frontend via Server-Sent Events (SSE)

---

## Architecture

### Data Flow

```
Video Input (Upload/Webcam)
    ↓
Frame Extraction (FrameExtractor)
    ↓
CNN Analysis (VideoAnalyzer)
    ├── Object Detection (YOLOv8)
    ├── Motion Detection (Frame Differencing)
    └── Scene Classification (HSV/Edges)
    ↓
Video Generation (VideoGenerationPipeline)
    ├── Object Consistency
    ├── Motion Smoothing
    ├── Frame Interpolation
    └── Annotation (Bounding Boxes, Labels)
    ↓
Output Video + JSON Analysis
```

### Core Components

#### 1. **FrameExtractor** (`vision_pipeline.py`)
- Extracts frames from video files at fixed FPS
- Captures live video from webcam
- Supports target FPS and duration constraints

**Methods:**
- `from_file(video_path, target_fps, max_duration)` → frames, fps
- `from_webcam(duration, target_fps, camera_index)` → frames, fps

#### 2. **VideoAnalyzer** (`vision_pipeline.py`)
Performs CNN-based analysis on video frames:

**Components:**
- **YOLOObjectDetector**: Uses YOLOv8 for object detection
  - Returns: `[{"class": str, "confidence": float, "box": [x1, y1, x2, y2]}]`
  
- **MotionDetector**: Detects motion via frame differencing
  - Returns: `(motion_detected: bool, motion_magnitude: float)`
  
- **SceneClassifier**: Classifies scene and extracts features
  - Returns: `(scene_type: str, features: dict)`

**Output:**
```python
VideoAnalysisResult(
    duration: str,           # "7s"
    fps: float,             # 15.0
    frame_count: int,       # 105
    objects: List[str],     # ["person", "laptop"]
    motion: bool,           # True
    motion_frames: int,     # 45
    dominant_scene: str,    # "indoor"
    activity_summary: str,  # "person working on laptop"
    frames: List[FrameAnalysis],  # Per-frame details
    confidence_scores: Dict[str, float],
)
```

#### 3. **VideoGenerationPipeline** (`video_generation.py`)
Generates output video guided by CNN analysis:

**Features:**
- **Object Consistency**: Blends frames in object regions with previous frame
- **Motion Smoothing**: Temporal filtering to reduce jitter
- **Frame Interpolation**: Linear interpolation between frames
- **Annotation**: Draws bounding boxes, labels, motion indicators

**Methods:**
- `generate(frames, analysis_result, output_path, fps, annotate, apply_interpolation, apply_smoothing)` → video_path

#### 4. **Django API Endpoints** (`vision_views.py`)

**POST `/api/vision/analyze/start/`**
- Starts a vision analysis job
- Request: multipart form data with video_file and settings
- Response: `{"job_id": str}`

**GET `/api/vision/analyze/status/?job_id=...`**
- Streams job progress via Server-Sent Events
- Events: extracting, extracted, analyzing, analyzed, progress, generating, complete, error

**GET `/api/vision/analyze/result/?job_id=...`**
- Returns final analysis and generated video
- Response: `{"status": str, "analysis": dict, "output_video_url": str}`

---

## Installation

### 1. Install Python Dependencies

```bash
cd backend
pip install -r requirements.txt
```

**Key packages:**
- `opencv-python>=4.8.0` - Video I/O and processing
- `ultralytics>=8.0.0` - YOLOv8 model and inference
- `numpy>=1.24.0` - Numerical operations
- `torch>=2.0.0` - Deep learning framework
- `torchvision>=0.15.0` - Vision utilities

### 2. Download YOLOv8 Model

The first time you run the analyzer, YOLOv8 will auto-download the model (~40 MB):

```python
from ultralytics import YOLO
model = YOLO("yolov8n.pt")  # Nano model (fastest)
```

Other options:
- `yolov8s.pt` - Small
- `yolov8m.pt` - Medium
- `yolov8l.pt` - Large (slower, more accurate)

### 3. Run Migrations

```bash
python manage.py migrate
```

This creates the `VisionAnalysisJob` table.

### 4. (Optional) Configure Celery

For async processing in production:

```bash
# Start Redis
redis-server

# Start Celery worker
celery -A pakna_council_backend worker -l info
```

---

## Usage

### Frontend

1. **Navigate to Vision Pipeline**
   - Click "Vision" button on landing page (requires login)
   - Or visit `/vision` directly

2. **Upload or Capture**
   - Select video source (Upload or Webcam)
   - For upload: Click to select video file
   - For webcam: Click "Start Webcam", then "Capture Frame"

3. **Configure Analysis**
   - Target FPS (5-30, default 15)
   - Max Duration (1-30s, default 10)
   - Enable YOLO detection
   - Annotate output (draw bounding boxes)
   - Interpolate frames (smoother motion)

4. **Start Analysis**
   - Click "Start Analysis"
   - Watch real-time progress stream
   - See results when complete

### Backend (Direct API)

**Example: Analyze uploaded video**

```bash
curl -X POST http://localhost:8000/api/vision/analyze/start/ \
  -F "video_file=@my_video.mp4" \
  -F "video_source=upload" \
  -F "target_fps=15" \
  -F "max_duration=10" \
  -F "enable_yolo=true" \
  -F "annotate_output=true"
```

**Example: Stream progress**

```bash
curl "http://localhost:8000/api/vision/analyze/status/?job_id=<job_id>"
```

**Example: Get results**

```bash
curl "http://localhost:8000/api/vision/analyze/result/?job_id=<job_id>"
```

### Python Scripting

```python
from app.vision_pipeline import VideoAnalyzer, FrameExtractor
from app.video_generation import VideoGenerationPipeline

# Extract frames
frames, fps = FrameExtractor.from_file("video.mp4", target_fps=15, max_duration=10)

# Analyze
analyzer = VideoAnalyzer(use_yolo=True, yolo_model="yolov8n.pt")
result = analyzer.analyze(frames, fps=fps)

# Generate output
generator = VideoGenerationPipeline()
output_path = generator.generate(
    frames,
    result,
    "output.mp4",
    fps=fps,
    annotate=True,
    apply_smoothing=True,
)

# Access results
print(f"Objects: {result.objects}")
print(f"Motion: {result.motion}")
print(f"Scene: {result.dominant_scene}")
```

---

## Configuration

### CNN Model Selection

In `vision_views.py`, change the analyzer initialization:

```python
# Use faster nano model (default)
analyzer = VideoAnalyzer(use_yolo=True, yolo_model="yolov8n.pt")

# Use more accurate medium model
analyzer = VideoAnalyzer(use_yolo=True, yolo_model="yolov8m.pt")

# Disable YOLO for faster processing
analyzer = VideoAnalyzer(use_yolo=False)
```

### Video Generation Settings

In `VisionAnalyzer.tsx` frontend component:

```typescript
const [settings, setSettings] = useState({
  targetFps: 15,           // Extract/generate at this FPS
  maxDuration: 10,         // Maximum video duration in seconds
  enableYolo: true,        // Enable YOLO detection
  annotateOutput: true,    // Draw bounding boxes
  interpolateFrames: false, // Generate intermediate frames
});
```

### Celery Configuration (Optional)

For async processing, ensure Celery is configured in `pakna_council_backend/celery.py`:

```python
app.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='UTC',
    enable_utc=True,
)
```

---

## Database Schema

**VisionAnalysisJob Model**

| Field | Type | Description |
|-------|------|-------------|
| id | UUID | Primary key |
| user | FK | Associated user |
| video_file | FileField | Input video |
| video_source | CharField | "upload" or "webcam" |
| target_fps | Float | Target FPS for extraction |
| max_duration | Float | Max video duration (seconds) |
| enable_yolo | Boolean | Enable object detection |
| annotate_output | Boolean | Annotate output video |
| interpolate_frames | Boolean | Interpolate frames |
| status | CharField | Job status |
| analysis_result | JSONField | Analysis output |
| output_video | FileField | Generated video |
| error | TextField | Error message if failed |
| created_at | DateTime | Created timestamp |
| updated_at | DateTime | Updated timestamp |

---

## Performance Optimization

### Reducing Latency

1. **Use nano model**: `yolov8n.pt` is ~10x faster than medium
   ```python
   analyzer = VideoAnalyzer(yolo_model="yolov8n.pt")
   ```

2. **Lower FPS**: Extract at 10 FPS instead of 15
   ```python
   frames, fps = FrameExtractor.from_file(path, target_fps=10)
   ```

3. **Disable features**:
   ```python
   # Skip YOLO detection
   analyzer = VideoAnalyzer(use_yolo=False)
   
   # Skip interpolation
   generator.generate(..., apply_interpolation=False)
   ```

4. **GPU Acceleration** (if available):
   - YOLOv8 automatically uses GPU if PyTorch detects CUDA
   - Verify: `python -c "import torch; print(torch.cuda.is_available())"`

### Expected Performance

| Operation | Duration | Model |
|-----------|----------|-------|
| Frame extraction (5s @ 15fps) | ~0.5s | - |
| YOLO inference (75 frames) | ~2-5s | yolov8n |
| Motion detection | ~0.5s | - |
| Scene classification | ~0.2s | - |
| Video generation (interpolation off) | ~1-2s | - |
| **Total** | **~5-10s** | yolov8n, 5s video |

---

## Troubleshooting

### Issue: "YOLOv8 not installed"
```bash
pip install ultralytics torch torchvision
```

### Issue: Webcam not accessible
- Ensure browser has camera permission
- Check `navigator.mediaDevices.getUserMedia` in console
- Grant permission when prompted

### Issue: Out of memory
- Reduce video FPS: `target_fps=10`
- Use smaller YOLOv8 model: `yolov8n.pt`
- Reduce max_duration

### Issue: Slow processing
- Use GPU if available: `pip install torch torchcuda`
- Use nano model: `yolov8n.pt`
- Disable annotation and interpolation

### Issue: CORS errors in frontend
- Ensure CORS headers are set (check Django middleware)
- Test with `curl` to isolate frontend vs backend issues

---

## API Response Examples

### Analysis Result JSON

```json
{
  "duration": "5.3s",
  "fps": 15.0,
  "frame_count": 80,
  "objects": ["person", "laptop", "keyboard"],
  "motion": true,
  "motion_frames": 32,
  "dominant_scene": "indoor",
  "activity_summary": "person working on laptop with keyboard",
  "confidence_scores": {
    "object_detection": 0.95,
    "motion_detection": 0.85,
    "scene_classification": 0.75
  },
  "frames_count": 80
}
```

### SSE Events

**extracting**
```json
{"event": "extracting", "data": "{\"message\": \"Extracting frames...\"}"}
```

**extracted**
```json
{"event": "extracted", "data": "{\"frame_count\": 80, \"fps\": 15.0}"}
```

**progress**
```json
{"event": "progress", "data": "{\"stage\": \"analysis\", \"current\": 40, \"total\": 80}"}
```

**complete**
```json
{"event": "complete", "data": "{\"analysis\": {...}, \"output_video_url\": \"/media/vision_outputs/...\"}"}
```

**error**
```json
{"event": "error", "data": "{\"error\": \"Error message\"}"}
```

---

## Future Enhancements

1. **Optical Flow**: More sophisticated motion tracking
2. **Semantic Segmentation**: Pixel-level object classification
3. **Pose Estimation**: Human pose detection and tracking
4. **Custom Models**: Support user-provided ONNX/TensorFlow models
5. **Batch Processing**: Analyze multiple videos in parallel
6. **3D Reconstruction**: Build 3D scenes from video frames
7. **Action Recognition**: Identify actions (walking, jumping, etc.)
8. **Audio Analysis**: Extract audio features and transcription

---

## References

- [YOLOv8 Docs](https://docs.ultralytics.com/)
- [OpenCV Docs](https://docs.opencv.org/)
- [Torch Docs](https://pytorch.org/docs/)
- [Django Streaming Response](https://docs.djangoproject.com/en/5.0/ref/request-response/#streaming-responses)
