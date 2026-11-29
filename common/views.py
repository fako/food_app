from django.contrib.auth import login as auth_login, logout as auth_logout
from django.contrib.auth.forms import AuthenticationForm
from django.http import HttpResponse, HttpResponseRedirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from common.htmx import HtmxHttpRequest, render_htmx


def home(request: HtmxHttpRequest) -> HttpResponse:
    return HttpResponseRedirect("/diary/")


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
