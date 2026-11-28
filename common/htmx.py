import os
from enum import Enum
from typing import Optional, Any
from collections.abc import Callable
from functools import wraps
from invoke import Context, Exit
from pydantic import UUID4

from django.conf import settings
from django.apps import apps
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.shortcuts import render
from django.utils.autoreload import BaseReloader
from django_htmx.middleware import HtmxDetails
from django_htmx.http import HttpResponseClientRedirect

from cli.web import build_tailwind


class HtmxHttpRequest(HttpRequest):
    htmx: Optional[HtmxDetails]


HtmxViewType = Callable[[HtmxHttpRequest, Any], HttpResponse]


def build_page_url_resolver(namespaces: list[str]) -> Callable[..., str]:
    def page_url(name: str, *args: Any, **kwargs: Any) -> str:
        url_name = ":".join([*namespaces, name]) if namespaces else name
        return reverse(url_name, args=args, kwargs=kwargs)
    return page_url


class Sections(Enum):
    MAIN = "main"


def watch_htmx_files(sender: BaseReloader, **kwargs: Any) -> None:
    """
    Register HTMX directories for Django's autoreloader and optionally rebuild Tailwind.
    """
    for config in apps.get_app_configs():
        htmx_dir = os.path.join(settings.BASE_DIR, config.label, "htmx")
        sender.watch_dir(htmx_dir, "**/*.htmx")
    try:


        context = Context()
        build_tailwind(context, is_server=True)
    except Exit as exc:
        print(f"Error running build_tailwind task: {exc}")


def render_htmx(request: HtmxHttpRequest, template: str, context: dict | None = None,
                section: Sections = Sections.MAIN) -> HttpResponse:
    context = context or {}
    if request.htmx:
        base_template = f"{section.value}.htmx"
    else:
        base_template = "base.htmx"

    namespaces = request.resolver_match.namespaces
    render_context = {
        "base_template": base_template,
        "page_url": build_page_url_resolver(namespaces),
    }
    render_context.update(context)
    return render(request, template, render_context)


def login_required(function: HtmxViewType) -> HtmxViewType:
    @wraps(function)
    def wrapper(request: HtmxHttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.user.is_authenticated:
            return function(request, *args, **kwargs)
        else:
            login_url = settings.LOGIN_URL
            next_url = request.get_full_path()
            redirect_url = f"{login_url}?next={next_url}"
            if request.htmx and request.htmx.boosted:
                return HttpResponseClientRedirect(redirect_url)
            else:
                return HttpResponseRedirect(redirect_url)
    return wrapper
