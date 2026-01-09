"""
Vision Council Models
- VisionCouncilSession: tracks council sessions
- VisionCouncilImage: tracks uploaded images
"""
from django.db import models

class VisionCouncilImage(models.Model):
    image = models.ImageField(upload_to='vision/')
    uploaded_at = models.DateTimeField(auto_now_add=True)
    file_type = models.CharField(max_length=16)
    size_mb = models.FloatField()
    is_xray = models.BooleanField(default=False)
    is_dicom = models.BooleanField(default=False)

    @staticmethod
    def validate_file(file):
        ext = file.name.split('.')[-1].lower()
        allowed = ['png', 'jpg', 'jpeg', 'dcm']
        if ext not in allowed:
            raise ValueError('Invalid file type.')
        size_mb = file.size / (1024 * 1024)
        max_mb = 20  # configurable
        if size_mb > max_mb:
            raise ValueError('File too large.')
        return ext, size_mb

class VisionCouncilSession(models.Model):
    image = models.ForeignKey(VisionCouncilImage, on_delete=models.CASCADE)
    prompt = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    session_id = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=32, default='pending')
    medical_mode = models.BooleanField(default=False)
