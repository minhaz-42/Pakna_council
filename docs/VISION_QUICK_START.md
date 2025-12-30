# Vision Pipeline - Quick Start Guide

## ⚡ 5-Minute Setup

### Prerequisites
- Python 3.9+
- Node.js 16+
- pip and npm

### Step 1: Install Backend Dependencies (2 min)
```bash
cd /Users/tanvir/Desktop/Pakna_council/backend
pip install -r requirements.txt
```

This installs:
- Django 5.2
- OpenCV 4.8
- YOLOv8 (ultralytics 8.0)
- PyTorch 2.0
- All other dependencies

### Step 2: Run Migrations (30 sec)
```bash
python manage.py migrate
```

Creates the `VisionAnalysisJob` database table.

### Step 3: Start Backend Server (20 sec)
```bash
python manage.py runserver
# Server runs on http://localhost:8000
```

### Step 4: Start Frontend (in new terminal, 1 min)
```bash
cd ../frontend
npm run dev
# Frontend runs on http://localhost:5173
```

### Step 5: Access Vision Pipeline (10 sec)
1. Open http://localhost:5173
2. Login or register
3. Click "Vision" button
4. Upload video or use webcam
5. Click "Start Analysis"
6. Watch real-time progress
7. View results and generated video

---

## 🎯 Basic Usage

### Upload and Analyze a Video
```bash
# 1. Open http://localhost:5173/vision
# 2. Click "Upload Video" radio button
# 3. Select video file (supports MP4, WebM, etc.)
# 4. Keep default settings:
#    - Target FPS: 15
#    - Max Duration: 10s
#    - Enable YOLO: Yes
#    - Annotate Output: Yes
# 5. Click "Start Analysis"
# 6. Wait for completion (~5-10 seconds for 5s video)
# 7. View results and download video
```

### API Endpoint Usage
```bash
# Start job
JOB_ID=$(curl -X POST http://localhost:8000/api/vision/analyze/start/ \
  -F "video_file=@my_video.mp4" \
  -F "video_source=upload" \
  -F "target_fps=15" \
  -F "max_duration=10" \
  -F "enable_yolo=true" \
  -F "annotate_output=true" | jq -r '.job_id')

echo "Job ID: $JOB_ID"

# Stream progress
curl "http://localhost:8000/api/vision/analyze/status/?job_id=$JOB_ID"

# Get results when complete
curl "http://localhost:8000/api/vision/analyze/result/?job_id=$JOB_ID"
```

---

## 🎮 UI Features

### Video Source Selection
- **Upload**: Select video file from computer
- **Webcam**: Capture frames from camera

### Configuration Options
| Setting | Default | Range | Effect |
|---------|---------|-------|--------|
| Target FPS | 15 | 5-30 | Frames per second |
| Max Duration | 10 | 1-30 | Maximum video length (seconds) |
| Enable YOLO | On | On/Off | Object detection |
| Annotate Output | On | On/Off | Draw bounding boxes |
| Interpolate Frames | Off | On/Off | Smooth motion |

### Results Display
- **Duration**: Video length
- **Scene**: Dominant scene type (indoor/outdoor/closeup)
- **Motion**: Whether motion was detected
- **Frames**: Total frame count
- **Objects**: List of detected objects
- **Activity**: Summary of detected activity
- **Video**: Playable generated video

---

## 🔍 What Gets Analyzed

### Object Detection (YOLO)
- **80 object classes**: person, car, dog, cat, phone, laptop, etc.
- **Per-frame detection**: Bounding boxes and confidence scores
- **Aggregation**: Unique objects list

### Motion Detection
- **Frame differencing**: Grayscale comparison between frames
- **Motion magnitude**: 0-1 normalized intensity
- **Motion presence**: Binary yes/no

### Scene Classification
- **Color analysis**: HSV histograms
- **Texture analysis**: Edge detection and density
- **Scene types**: indoor, outdoor, closeup, landscape, unknown

### Output
```json
{
  "duration": "7.0s",
  "fps": 15.0,
  "frame_count": 105,
  "objects": ["person", "laptop"],
  "motion": true,
  "motion_frames": 45,
  "dominant_scene": "indoor",
  "activity_summary": "person working on laptop",
  "confidence_scores": {
    "object_detection": 0.95,
    "motion_detection": 0.85,
    "scene_classification": 0.75
  }
}
```

---

## ⚙️ Configuration

### Model Selection
Edit `backend/app/vision_views.py`:

```python
# Line ~150, in process_vision_job function
analyzer = VideoAnalyzer(
    use_yolo=job.enable_yolo,
    yolo_model="yolov8n.pt"  # Change this:
    # "yolov8n.pt" - Nano (fastest)
    # "yolov8s.pt" - Small (balanced)
    # "yolov8m.pt" - Medium (slower, more accurate)
)
```

### Performance Tuning
```python
# Use lighter settings for faster processing
settings = {
    "targetFps": 10,           # Lower = fewer frames
    "maxDuration": 5,          # Shorter = less processing
    "enableYolo": True,        # Disable for speed
    "annotateOutput": False,   # Disable for speed
    "interpolateFrames": False,# Disable for speed
}
```

### Async Processing
For larger videos, enable Celery (optional):

```bash
# Start Redis (if not running)
redis-server

# In new terminal
celery -A pakna_council_backend worker -l info
```

Then jobs process asynchronously.

---

## 🐛 Troubleshooting

### Issue: "Cannot open video file"
**Solution**: Ensure video format is supported (MP4, WebM, AVI)
```bash
# Check video file
ffprobe my_video.mp4
```

### Issue: "YOLOv8 not installed"
**Solution**: Install missing package
```bash
pip install ultralytics torch torchvision
```

### Issue: Webcam not working
**Solution**: Grant camera permission in browser
1. Check browser's camera permission
2. Allow when prompted
3. Restart browser if needed

### Issue: "Out of memory" error
**Solution**: Reduce video size/duration
```json
{
  "targetFps": 10,      // Lower FPS
  "maxDuration": 5,     // Shorter duration
  "enableYolo": false,  // Disable detection (optional)
}
```

### Issue: Very slow processing
**Solution**: Use faster settings
```json
{
  "targetFps": 10,
  "maxDuration": 5,
  "annotateOutput": false,
  "interpolateFrames": false,
}
```

### Issue: 404 on /api/vision/analyze/start/
**Solution**: Ensure migrations ran
```bash
python manage.py migrate
```

---

## 📊 Performance Tips

### For Fast Processing (< 5 seconds per video)
```json
{
  "targetFps": 10,
  "maxDuration": 5,
  "enableYolo": true,
  "annotateOutput": false,
  "interpolateFrames": false
}
```

### For High Quality (10-15 seconds per video)
```json
{
  "targetFps": 15,
  "maxDuration": 10,
  "enableYolo": true,
  "annotateOutput": true,
  "interpolateFrames": true
}
```

### For GPU Acceleration (if available)
```bash
# Install CUDA support
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu118
```

Check GPU availability:
```python
import torch
print(torch.cuda.is_available())  # Should print True
```

---

## 📚 Documentation Links

- **Full Guide**: [VISION_PIPELINE.md](./VISION_PIPELINE.md)
- **Implementation Details**: [IMPLEMENTATION_SUMMARY.md](./IMPLEMENTATION_SUMMARY.md)
- **API Reference**: [vision_views.py](../backend/app/vision_views.py)
- **CNN Module**: [vision_pipeline.py](../backend/app/vision_pipeline.py)
- **Generation Module**: [video_generation.py](../backend/app/video_generation.py)

---

## 🚀 Next Steps

1. ✅ **Set up** - Follow steps 1-5 above
2. ✅ **Try it** - Upload a video and analyze
3. 📖 **Read docs** - Check VISION_PIPELINE.md for advanced features
4. 🧪 **Run tests** - `pytest tests/test_vision_pipeline.py -v`
5. 🔧 **Customize** - Modify models, settings, or add features

---

## 💡 Example Use Cases

### 1. Analyze Lecture Recording
```bash
# Input: lecture.mp4 (10 minutes)
# Settings: Keep defaults
# Output: JSON with detected objects, motion, scene
# Use: Extract summary of who/what appeared in lecture
```

### 2. Security Footage Analysis
```bash
# Input: surveillance.mp4 (1 hour)
# Settings: target_fps=5, max_duration=60, enable_yolo=true
# Output: Detected people, motion patterns, scene types
# Use: Identify suspicious activity automatically
```

### 3. Content Creator Tool
```bash
# Input: gameplay.mp4 (5 minutes)
# Settings: Keep defaults, annotate_output=true, interpolate_frames=true
# Output: Video with bounding boxes around objects
# Use: Auto-annotate video content
```

### 4. Research/Analysis
```bash
# Input: experimental_video.mp4
# Settings: enable_yolo=true, annotate_output=false
# Output: Detailed JSON analysis
# Use: Extract data for further analysis
```

---

## 🎓 Learning Path

1. **Beginner**: Run through UI, observe results
2. **Intermediate**: Use API endpoints directly
3. **Advanced**: Modify code, use Python SDK
4. **Expert**: Fine-tune YOLO, add custom models

---

## ✨ Key Stats

- **Installation time**: ~3 minutes
- **First run**: ~5-10 seconds for 5s video
- **Supported formats**: MP4, WebM, AVI, MOV
- **Detected objects**: 80 classes (COCO dataset)
- **Scene types**: 5 categories
- **Confidence scores**: Per-detection and per-stage

---

## 🆘 Getting Help

1. Check [VISION_PIPELINE.md](./VISION_PIPELINE.md) troubleshooting section
2. Review logs: `backend/logs/` or terminal output
3. Check Django error messages: http://localhost:8000/api/health/
4. Verify all dependencies: `pip list | grep -E 'torch|opencv|ultralytics'`

---

**Happy Analyzing! 🎉**
