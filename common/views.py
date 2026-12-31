from django.conf import settings
from django.contrib.auth import login as auth_login, logout as auth_logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.staticfiles.storage import staticfiles_storage
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from common.htmx import HtmxHttpRequest, render_htmx


def home(request: HtmxHttpRequest) -> HttpResponse:
    return HttpResponseRedirect("/diary/")


def manifest(request: HttpRequest) -> JsonResponse:
    """
    The web app manifest: what Chrome (and Safari) use when the app is installed or added to a home screen.
    Browsers fetch it without cookies, so it does not require a login.
    """
    # PNG only: Android draws home screen icons from bitmaps and may choose an SVG as the largest and then fail
    def icon(path: str, size: str, purpose: str = "any") -> dict[str, str]:
        return {"src": staticfiles_storage.url(path), "sizes": size, "type": "image/png", "purpose": purpose}

    return JsonResponse({
        "id": "/",
        "name": "Food App",
        "short_name": "Food App",
        "start_url": "/diary/",
        "scope": "/",
        "display": "standalone",
        "theme_color": "#047857",
        "background_color": "#f5fefa",
        "icons": [
            icon("icons/icon-192.png", "192x192"),
            icon("icons/icon-512.png", "512x512"),
            icon("icons/icon-maskable-192.png", "192x192", purpose="maskable"),
            icon("icons/icon-maskable-512.png", "512x512", purpose="maskable"),
        ],
    }, content_type="application/manifest+json")


def favicon(request: HttpRequest) -> HttpResponse:
    # Browsers and other clients ask for /favicon.ico on their own, without looking at the page
    return HttpResponseRedirect(staticfiles_storage.url("icons/favicon.ico"))


@never_cache
def version(request: HttpRequest) -> JsonResponse:
    """
    The version that is live now. Open pages ask for it when they get focus and reload when it differs from theirs.
    Public, so the login page can do the same.
    """
    return JsonResponse({"version": settings.APP_VERSION})


def login(request: HtmxHttpRequest) -> HttpResponse:
    next_url = request.POST.get("next") or request.GET.get("next") or "/diary/"
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        next_url = "/diary/"
    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        auth_login(request, form.get_user())
        # A full page load, so the page gets a fresh CSRF token
        return HttpResponseRedirect(next_url)
    return render_htmx(request, "login.htmx", {"form": form, "next": next_url})


@require_POST
def logout(request: HtmxHttpRequest) -> HttpResponse:
    auth_logout(request)
    return HttpResponseRedirect("/login/")
