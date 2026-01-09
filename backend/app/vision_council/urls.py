from django.urls import path
from . import views

urlpatterns = [
    path('upload/', views.upload_image, name='vision_council_upload'),
    path('stream/start/', views.start_council_session, name='vision_council_stream_start'),
    path('stream/', views.stream_council, name='vision_council_stream'),
]
