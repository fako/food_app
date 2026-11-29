from django.apps import AppConfig
from django.conf import settings


class CommonConfig(AppConfig):
    name = "common"

    def ready(self) -> None:
        if settings.DEBUG:
            from django.utils.autoreload import autoreload_started

            from common.htmx import watch_htmx_files

            autoreload_started.connect(watch_htmx_files)
