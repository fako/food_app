import hashlib
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.contrib.staticfiles import finders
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


_static_versions: dict[Path, tuple[float, str]] = {}


def static_file(path: str) -> Path | None:
    """
    The file a static path is served from: the collected copy when there is one, else the app's own file.
    """
    collected = Path(settings.STATIC_ROOT, path) if settings.STATIC_ROOT else None
    if collected and collected.is_file():
        return collected
    found = finders.find(path)
    return Path(found) if found else None


def static(path: str) -> str:
    """
    The URL of a static file with a hash of its content, like /static/css/app.css?v=3f2a1b9c0d4e. The web server
    tells browsers to cache static files for a long time without checking back, so a changed file needs a new URL
    to reach browsers that cached the old one. The hash is computed again whenever the file changes on disk.
    """
    url = staticfiles_storage.url(path)
    file_path = static_file(path)
    try:
        modified = file_path.stat().st_mtime if file_path else None
    except OSError:
        modified = None
    if modified is None:
        return url
    version = _static_versions.get(file_path)
    if version is None or version[0] != modified:
        digest = hashlib.md5(file_path.read_bytes(), usedforsecurity=False).hexdigest()[:12]
        version = (modified, digest)
        _static_versions[file_path] = version
    return f"{url}?v={version[1]}"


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
    env.globals["static"] = static
    env.globals["url"] = reverse
    env.globals["django_htmx_script"] = django_htmx_script
    env.globals["icon"] = icon
    env.globals["today"] = today
    env.globals["day_label"] = short_day_label
    env.filters["number"] = number
    env.filters["amount"] = amount
    return env
