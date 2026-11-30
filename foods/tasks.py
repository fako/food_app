from celery import shared_task

from foods import autofill


@shared_task(ignore_result=True)
def fill_missing_nutrition() -> str:
    """
    Lets the nutrition estimator (Claude Haiku by default) fill in missing nutritional values.
    Beat runs this every 5 minutes (CELERY_BEAT_SCHEDULE).
    """
    return str(autofill.fill_missing_nutrition())
