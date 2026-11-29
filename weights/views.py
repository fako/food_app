from datetime import timedelta

from django.http import HttpResponse
from django.shortcuts import render

from common.dates import today
from common.htmx import HtmxHttpRequest, login_required, render_htmx
from common.http import htmx_redirect
from weights.charts import PERIODS, build_chart, get_period
from weights.forms import WeightLogForm
from weights.models import WeightLog


@login_required
def index(request: HtmxHttpRequest) -> HttpResponse:
    period = get_period(request.GET.get("period"))
    end = today()
    start = end - timedelta(days=period.days - 1)
    logs = WeightLog.objects.filter(user=request.user)
    chart = build_chart(
        logs={log.day: log.weight for log in logs.filter(day__gte=start, day__lte=end)},
        last_known=logs.filter(day__lt=start).values_list("weight", flat=True).first(),  # ordered by -day
        period=period,
        end=end,
    )
    return render_htmx(request, "weights/index.htmx", {
        "period": period,
        "periods": PERIODS,
        "chart": chart,
        "recent_logs": logs[:10],
    })


@login_required
def add(request: HtmxHttpRequest) -> HttpResponse:
    period = get_period(request.POST.get("period") or request.GET.get("period"))
    form = WeightLogForm(request.POST or None, initial={"day": today()})
    if request.method == "POST" and form.is_valid():
        # One weight per day: logging a day again replaces it
        log, created = WeightLog.objects.update_or_create(
            user=request.user, day=form.cleaned_data["day"], defaults={"weight": form.cleaned_data["weight"]},
        )
        message = f"Logged {log.weight} kg" if created else f"Updated to {log.weight} kg"
        return htmx_redirect(request, f"/weight/?period={period.key}", closeSheet=True, toast=message)
    last = WeightLog.objects.filter(user=request.user).first()
    if not form.is_bound and last:
        form.initial["weight"] = last.weight
    return render(request, "weights/add.htmx", {"form": form, "period": period})
