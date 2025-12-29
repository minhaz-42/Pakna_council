from django.urls import path
from .views import StartVideoView, stream_view, status_view
from .async_views import AsyncStreamView

urlpatterns = [
    path("start/", StartVideoView.as_view(), name="video-start"),
    path("stream/", stream_view, name="video-stream"),
    path("status/", status_view, name="video-status"),
    path("stream_async/", AsyncStreamView.as_view(), name="video-stream-async"),
]
