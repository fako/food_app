import json

from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django_htmx.http import HttpResponseLocation


def htmx_redirect(request: HttpRequest, url: str, **events: object) -> HttpResponse:
    """
    Navigates to url. HTMX requests swap the new page into #page (and push it to history) without a reload.
    """
    if getattr(request, "htmx", None):
        response: HttpResponse = HttpResponseLocation(url, target="#page", swap="innerHTML show:window:top")
    else:
        response = HttpResponseRedirect(url)
    return trigger(response, **events)


def trigger(response: HttpResponse, **events: object) -> HttpResponse:
    """
    Adds client side events to a response: trigger(response, closeSheet=True, toast="Saved").
    Merges with events that are already set on the response.
    """
    events = {name: value for name, value in events.items() if value is not None and value is not False}
    if not events:
        return response
    existing = response.headers.get("HX-Trigger")
    merged = json.loads(existing) if existing else {}
    merged.update(events)
    response.headers["HX-Trigger"] = json.dumps(merged)
    return response


def stay_in_history(request: HttpRequest, response: HttpResponse) -> HttpResponse:
    """
    For a page that saves a form and shows itself again: replace its history entry instead of adding one, so the
    back button still goes to where the user came from.
    """
    if getattr(request, "htmx", None):
        response.headers["HX-Replace-Url"] = request.get_full_path()
    return response
