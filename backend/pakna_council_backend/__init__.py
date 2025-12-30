try:
    from .celery import app as celery_app
except (ImportError, ModuleNotFoundError):
    # Celery is optional - project can run without it
    pass

__all__ = ("celery_app",)

