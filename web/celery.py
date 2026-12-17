"""
The Celery application for this workspace.

A CeleryRuntime runs this with `celery --app web worker`, which imports
web/__init__.py and picks up the app exported there. Configured with {"beat": true},
the same worker also runs beat, which queues the periodic tasks in beat_schedule below.
"""
import os
from pathlib import Path

from celery import Celery


HOME_DIR = Path(__file__).resolve().parent.parent

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "web.settings")

app = Celery("foopp")

# Defaults first, so any CELERY_ prefixed Django setting below can still override them. The queue is
# named after the workspace because every workspace shares one Redis.
app.conf.update(
    broker_url=os.environ.get("CELERY_BROKER_URL", "redis://redis:6379/0"),
    result_backend=os.environ.get("CELERY_RESULT_BACKEND", "redis://redis:6379/0"),
    task_default_queue="foopp",
    task_track_started=True,
    # Crontab schedules below are read in this timezone.
    timezone="UTC",
    # Periodic tasks, queued by beat. Each entry goes to task_default_queue unless its "options" name
    # another queue, and the worker has to consume whichever queue that is.
    beat_schedule={
        "fill-missing-nutrition": {
            "task": "foods.tasks.fill_missing_nutrition",
            "schedule": 5 * 60,
            # A run that waited in the queue until the next one is due is dropped, so runs don't pile up
            "options": {"expires": 5 * 60},
        },
    },
    # Beat remembers when each entry last ran in this file. An absolute path in the home directory, so
    # it does not depend on where the process starts and needs no directory to be created first.
    beat_schedule_filename=str(HOME_DIR / ".celerybeat-schedule"),
)
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


@app.task(bind=True, ignore_result=True)
def debug_task(self) -> str:
    """A task to prove the worker is alive. Queue it with debug_task.delay() from a Django shell."""
    return f"celery is running as {self.request.id}"
