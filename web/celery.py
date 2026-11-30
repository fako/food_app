"""
The Celery application for this workspace.

A CeleryRuntime runs this with `celery --app web worker`, which imports
web/__init__.py and picks up the app exported there.
"""
import os
from pathlib import Path

from celery import Celery, bootsteps
from celery.worker.components import Beat


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "web.settings")

app = Celery("foopp")

# Defaults first, so any CELERY_ prefixed Django setting below can still override them. The queue is
# named after the workspace because every workspace shares one Redis.
app.conf.update(
    broker_url=os.environ.get("CELERY_BROKER_URL", "redis://redis:6379/0"),
    result_backend=os.environ.get("CELERY_RESULT_BACKEND", "redis://redis:6379/0"),
    task_default_queue="foopp",
    task_track_started=True,
    timezone="UTC",
)
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


class EmbeddedBeat(Beat):
    """
    Starts beat inside the worker, like `celery worker --beat` does, because the runtime starts the worker without
    that flag. Beat queues the periodic jobs in CELERY_BEAT_SCHEDULE. When the worker does get --beat, Celery's own
    step runs beat and this one stays out of the way.
    Every worker of this app starts a beat: the jobs it queues have to cope with running twice at the same time.
    """

    label = "EmbeddedBeat"

    def __init__(self, worker, beat=False, **kwargs):
        bootsteps.StartStopStep.__init__(self, worker, beat=beat, **kwargs)
        self.enabled = not beat

    def create(self, worker):
        # Beat keeps its schedule in a file under data/, which a fresh checkout doesn't have (it's not in git)
        Path(worker.schedule_filename).parent.mkdir(parents=True, exist_ok=True)
        return super().create(worker)


app.steps["worker"].add(EmbeddedBeat)


@app.task(bind=True, ignore_result=True)
def debug_task(self) -> str:
    """A task to prove the worker is alive. Queue it with debug_task.delay() from a Django shell."""
    return f"celery is running as {self.request.id}"
