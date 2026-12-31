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


def number(value: float | int | None, decimals: int = 0) -> str:
    """
    Formats a number for display: rounded, with thousand separators and without a trailing ".0".
    """
    if value is None:
        return ""
    formatted = f"{value:,.{decimals}f}"
    if decimals and "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return "0" if formatted == "-0" else formatted


def amount(value: float | int | None, decimals: int = 0) -> str:
    """
    Like number, but shows a dash for an unknown value.
    """
    return "–" if value is None else number(value, decimals)


def environment(**options):
    from common.dates import short_day_label, today
    from common.icons import icon

    options["loader"] = ChoiceLoader([HtmxLoader()])
    options.setdefault("autoescape", True)
    env = Environment(**options)
    env.globals["static"] = staticfiles_storage.url
    env.globals["app_version"] = settings.APP_VERSION
    env.globals["url"] = reverse
    env.globals["django_htmx_script"] = django_htmx_script
    env.globals["icon"] = icon
    env.globals["today"] = today
    env.globals["day_label"] = short_day_label
    env.filters["number"] = number
    env.filters["amount"] = amount
    return env
