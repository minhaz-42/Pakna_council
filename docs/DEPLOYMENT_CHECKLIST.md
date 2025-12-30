# Vision Pipeline - Deployment & Integration Checklist

## ✅ Pre-Deployment Verification

### Backend Setup
- [ ] `pip install -r requirements.txt` completed successfully
- [ ] All CV dependencies installed:
  - [ ] opencv-python
  - [ ] ultralytics
  - [ ] torch
  - [ ] torchvision
  - [ ] numpy
- [ ] Database migrations applied: `python manage.py migrate`
- [ ] `VisionAnalysisJob` table exists in database
- [ ] Django server starts without errors: `python manage.py runserver`
- [ ] API endpoints accessible:
  - [ ] POST `/api/vision/analyze/start/`
  - [ ] GET `/api/vision/analyze/status/`
  - [ ] GET `/api/vision/analyze/result/`

### Frontend Setup
- [ ] `npm install` completed in frontend directory
- [ ] React component files created:
  - [ ] `src/components/VisionAnalyzer.tsx`
  - [ ] `src/pages/VisionAnalysisPage.tsx`
- [ ] App.tsx updated with vision view routing
- [ ] councilStore.ts extended with vision support
- [ ] LandingPage.tsx updated with Vision button
- [ ] Frontend runs without errors: `npm run dev`
- [ ] Vision page accessible at `/vision`

### Integration
- [ ] URLs configured in `app/urls.py`
- [ ] Models migrated (`0005_visionanalysisjob.py`)
- [ ] API views registered (`vision_views.py`)
- [ ] Frontend routing working
- [ ] SSE event streaming working

---

## 🧪 Testing Checklist

### Unit Tests
- [ ] Run: `pytest tests/test_vision_pipeline.py -v`
- [ ] All tests pass
- [ ] Frame extraction tests ✓
- [ ] Motion detection tests ✓
- [ ] Scene classification tests ✓
- [ ] Video generation tests ✓
- [ ] End-to-end pipeline tests ✓

### Manual Testing
- [ ] Upload video via UI
  - [ ] File selection works
  - [ ] File preview shows correct file
  - [ ] Upload button enabled
  
- [ ] Webcam capture
  - [ ] Camera permission requested
  - [ ] Camera preview displayed
  - [ ] Capture button works
  
- [ ] Configuration options
  - [ ] FPS slider works (5-30)
  - [ ] Duration slider works (1-30s)
  - [ ] Checkboxes toggle correctly
  - [ ] Settings persist
  
- [ ] Analysis execution
  - [ ] "Start Analysis" button works
  - [ ] Job ID returned
  - [ ] SSE events received
  - [ ] Progress bar updates
  - [ ] Status changes: extracting → analyzing → generating → complete
  
- [ ] Results display
  - [ ] Analysis JSON displayed
  - [ ] Objects list shown
  - [ ] Motion indicator present
  - [ ] Scene type displayed
  - [ ] Activity summary visible
  - [ ] Output video playable
  
- [ ] Error handling
  - [ ] No file selected → error message
  - [ ] Invalid video format → graceful handling
  - [ ] Server error → error displayed
  - [ ] Job cancellation works

### API Testing
```bash
# Test 1: Start job
curl -X POST http://localhost:8000/api/vision/analyze/start/ \
  -F "video_file=@test_video.mp4" \
  -F "video_source=upload" \
  -F "target_fps=15" \
  -F "max_duration=10"
# Expected: {"job_id": "..."}

# Test 2: Stream status
curl "http://localhost:8000/api/vision/analyze/status/?job_id=$JOB_ID"
# Expected: SSE events

# Test 3: Get result
curl "http://localhost:8000/api/vision/analyze/result/?job_id=$JOB_ID"
# Expected: {"status": "complete", "analysis": {...}}

# Test 4: Invalid job ID
curl "http://localhost:8000/api/vision/analyze/result/?job_id=invalid"
# Expected: {"error": "Job not found"}
```

---

## 🔐 Security Checklist

- [ ] File upload size limits enforced
- [ ] File type validation (video only)
- [ ] Temporary files cleaned up
- [ ] User data isolated (user FK in model)
- [ ] API permissions checked (currently AllowAny, can be restricted)
- [ ] Error messages don't leak sensitive info
- [ ] Database credentials not in code
- [ ] No hardcoded API keys
- [ ] CORS properly configured
- [ ] CSRF tokens included in forms

### Hardening (Optional)
- [ ] Add `@permission_classes([IsAuthenticated])`
- [ ] Rate limiting on API endpoints
- [ ] File size validation (max 500MB)
- [ ] Video codec whitelist
- [ ] Timeout on processing (30 min)
- [ ] Cleanup old jobs (> 7 days)

---

## 📦 Deployment Checklist

### Production Settings
- [ ] DEBUG = False in Django settings
- [ ] ALLOWED_HOSTS configured
- [ ] STATIC_ROOT set correctly
- [ ] MEDIA_ROOT on persistent storage
- [ ] Database backed up
- [ ] Migrations backed up
- [ ] Error logging configured
- [ ] Celery worker configured (optional)

### Media Storage
- [ ] `media/vision_inputs/` directory exists
- [ ] `media/vision_outputs/` directory exists
- [ ] Directories have correct permissions (755)
- [ ] Storage has sufficient disk space (10GB+ recommended)
- [ ] Automatic cleanup job configured

### Monitoring
- [ ] Job status tracking implemented
- [ ] Error logging in place
- [ ] Performance monitoring active
- [ ] Database indexes created:
  ```python
  # In models.py
  class VisionAnalysisJob:
      class Meta:
          indexes = [
              models.Index(fields=['status', '-created_at']),
              models.Index(fields=['user', '-created_at']),
          ]
  ```

### Scaling
- [ ] Celery worker pool configured
- [ ] Redis connection pooling set up
- [ ] Database connection pooling configured
- [ ] Static files cached in CDN
- [ ] Media files served from CDN
- [ ] Load balancer configured

---

## 🚀 Launch Checklist

### Final Verification
- [ ] Backend migrations complete
- [ ] Frontend build succeeds: `npm run build`
- [ ] All tests pass
- [ ] No console errors/warnings
- [ ] Documentation complete
- [ ] README updated with vision section
- [ ] User onboarding guide available

### User Communication
- [ ] Vision feature announced
- [ ] Tutorial/docs published
- [ ] Support contacts provided
- [ ] Feedback channel established
- [ ] Known limitations documented

### Post-Launch
- [ ] Monitor error rates
- [ ] Track feature usage
- [ ] Collect user feedback
- [ ] Adjust performance settings as needed
- [ ] Plan for updates/improvements

---

## 📋 Configuration Verification

### Django Settings (settings.py)
```python
# Verify presence of:
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Video-specific settings (add if needed):
VISION_SETTINGS = {
    'max_video_size': 500_000_000,  # 500MB
    'allowed_formats': ['mp4', 'webm', 'avi', 'mov'],
    'cleanup_days': 7,
    'default_yolo_model': 'yolov8n.pt',
}
```

### Frontend .env (if needed)
```
VITE_API_BASE=http://localhost:8000
VITE_VIDEO_SIZE_LIMIT=500000000
```

### Celery (optional, celery.py)
```python
# Verify Celery task registration:
@shared_task
def vision_pipeline_task(job_id: str):
    process_vision_job(job_id)
```

---

## 🛠️ Troubleshooting During Deployment

### Problem: ModuleNotFoundError ultralytics
```bash
# Solution:
pip install -U ultralytics
# Or for specific version:
pip install ultralytics==8.0.0
```

### Problem: YOLO model download fails
```bash
# Solution: Manual download
python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"
# Or download manually:
wget https://github.com/ultralytics/assets/releases/download/v0.0.0/yolov8n.pt
```

### Problem: Permission denied on media folder
```bash
# Solution:
chmod 755 backend/media/
chmod 755 backend/media/vision_inputs/
chmod 755 backend/media/vision_outputs/
```

### Problem: Database locked
```bash
# Solution:
python manage.py migrate --noinput
# Or restart Django server
```

### Problem: Celery not processing jobs
```bash
# Verify Redis running:
redis-cli ping  # Should return PONG

# Verify Celery worker:
celery -A pakna_council_backend inspect active

# Restart if needed:
pkill -f "celery worker"
celery -A pakna_council_backend worker -l info
```

---

## 📊 Performance Baseline

Record these metrics after deployment:

- [ ] Average analysis time for 5s video: _____ seconds
- [ ] P95 analysis time: _____ seconds
- [ ] Peak concurrent jobs handled: _____ jobs
- [ ] Average output video size: _____ MB
- [ ] Database query time for job lookup: _____ ms
- [ ] SSE event latency: _____ ms

---

## 🔄 Maintenance Schedule

### Weekly
- [ ] Check job status logs
- [ ] Verify no orphaned files
- [ ] Monitor disk usage
- [ ] Check error rates

### Monthly
- [ ] Database backup verification
- [ ] Update dependencies: `pip install --upgrade -r requirements.txt`
- [ ] Clean up old jobs
- [ ] Review performance metrics

### Quarterly
- [ ] Update YOLO model if new version available
- [ ] Review and optimize slowest jobs
- [ ] Update documentation
- [ ] Plan new features

---

## 🎯 Success Criteria

The deployment is successful when:

✅ Backend API endpoints return correct responses
✅ Frontend UI loads without errors
✅ Video upload works end-to-end
✅ Analysis completes in < 15 seconds for 5s video
✅ SSE events stream in real-time
✅ Generated videos play correctly
✅ All tests pass
✅ No error messages in browser console
✅ No error messages in Django logs
✅ Database contains completed jobs
✅ Media files stored correctly

---

## 📞 Support & Escalation

If issues occur:

1. Check logs: `python manage.py check`
2. Review documentation: [VISION_PIPELINE.md](./VISION_PIPELINE.md)
3. Run tests: `pytest tests/test_vision_pipeline.py -v`
4. Check API directly: `curl http://localhost:8000/api/health/`
5. Monitor resource usage: `top`, `df -h`
6. Enable debug logging: Set `DEBUG = True` temporarily

---

## ✅ Sign-Off

- [ ] All checks completed
- [ ] No critical issues found
- [ ] Performance acceptable
- [ ] Documentation complete
- [ ] Team trained
- [ ] Deployment approved

**Deployment Date**: _____________
**Deployed By**: _____________
**Notes**: _____________________________________________

---

**Ready for Production! 🚀**
