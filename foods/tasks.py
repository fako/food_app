from celery import shared_task

from foods import autofill


@shared_task(ignore_result=True)
def fill_missing_nutrition() -> str:
    """
    Lets the nutrition estimator (Claude Haiku by default) fill in missing nutritional values.
    Beat runs this every 5 minutes (beat_schedule in web/celery.py).
    """
    return str(autofill.fill_missing_nutrition())
