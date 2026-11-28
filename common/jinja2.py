from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.contrib.staticfiles.storage import staticfiles_storage
from django.urls import reverse
from jinja2 import Environment, FileSystemLoader, ChoiceLoader
from markupsafe import Markup


class HtmxLoader(FileSystemLoader):
    def __init__(self) -> None:
        paths = []
        for config in apps.get_app_configs():
            htmx_dir = Path(settings.BASE_DIR) / config.label / "htmx"
            if htmx_dir.is_dir():
                paths.append(str(htmx_dir))
        super().__init__(paths)


def django_htmx_script() -> Markup:
    try:
        from django_htmx.jinja2 import django_htmx_script as _script

        return Markup(_script())
    except ImportError:
        return Markup("")


def environment(**options):
    options["loader"] = ChoiceLoader([HtmxLoader()])
    options.setdefault("autoescape", True)
    env = Environment(**options)
    env.globals["static"] = staticfiles_storage.url
    env.globals["url"] = reverse
    env.globals["django_htmx_script"] = django_htmx_script
    return env
