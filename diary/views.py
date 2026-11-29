from datetime import date, timedelta

from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST
from django_htmx.http import reswap, retarget

from common.dates import month_grid, parse_day, shift_month, short_day_label, today
from common.htmx import HtmxHttpRequest, login_required, render_htmx
from common.http import trigger
from diary import services
from diary.forms import GramsForm, NutritionGoalForm
from diary.models import FoodLog, MealRecipe, NutritionGoal, Section
from foods.forms import food_item_form
from foods.models import FoodItem
from foods.nutrition import get_nutrition_estimator
from recipes.models import Recipe


SEARCH_LIMIT = 30


def render_section(request: HtmxHttpRequest, day: date, section: Section, **events: object) -> HttpResponse:
    """
    The updated section, plus the day's calories summary as an out of band swap.
    """
    response = render(request, "diary/section_update.htmx", {
        "day": day,
        "section": services.get_diary_section(request.user, day, section),
        "diary_day": services.get_diary_day(request.user, day),
    })
    return trigger(response, **events)


@login_required
def day_view(request: HtmxHttpRequest, day: date | None = None) -> HttpResponse:
    day = day or today()
    return render_htmx(request, "diary/day.htmx", {
        "day": day,
        "diary_day": services.get_diary_day(request.user, day),
        "previous_day": day - timedelta(days=1),
        "next_day": day + timedelta(days=1),
    })


@login_required
def budget(request: HtmxHttpRequest, day: date) -> HttpResponse:
    return render(request, "diary/budget.htmx", {
        "day": day,
        "diary_day": services.get_diary_day(request.user, day),
    })


@login_required
def goals(request: HtmxHttpRequest, day: date) -> HttpResponse:
    form = NutritionGoalForm(request.POST or None, instance=NutritionGoal.for_user(request.user))
    if request.method == "POST" and form.is_valid():
        form.save()
        response = render(request, "diary/budget.htmx", {
            "day": day,
            "diary_day": services.get_diary_day(request.user, day),
            "update_summary": True,
        })
        return trigger(response, toast="Goals saved")
    return render(request, "diary/goals.htmx", {"day": day, "form": form})


@login_required
def calendar(request: HtmxHttpRequest) -> HttpResponse:
    """
    A month calendar in a sheet. In "goto" mode days link to the diary, in "copy" mode they copy a meal there.
    """
    mode = "copy" if request.GET.get("mode") == "copy" else "goto"
    current = today()
    selected = parse_day(request.GET.get("day"), current)
    section = None
    to_section = None
    if mode == "copy":
        try:
            section = Section(request.GET.get("section"))
        except ValueError:
            mode = "goto"
        else:
            try:
                to_section = Section(request.GET.get("to_section"))
            except ValueError:
                to_section = section
    try:
        year = int(request.GET.get("year") or selected.year)
        month = int(request.GET.get("month") or selected.month)
        date(year, month, 1)
    except ValueError:
        year, month = selected.year, selected.month
    if step := request.GET.get("step"):
        year, month = shift_month(year, month, -1 if step == "previous" else 1)

    weeks = month_grid(year, month)
    logged_days = set(
        FoodLog.objects
        .filter(user=request.user, day__gte=weeks[0][0], day__lte=weeks[-1][-1])
        .values_list("day", flat=True)
        .distinct()
    )
    first_logged = FoodLog.objects.filter(user=request.user).order_by("day").values_list("day", flat=True).first()
    first_year = min(first_logged.year if first_logged else current.year, current.year - 1, year)
    return render(request, "diary/calendar.htmx", {
        "mode": mode,
        "section": section,
        "to_section": to_section,
        "sections": list(Section),
        "selected": selected,
        "current": current,
        "year": year,
        "month": month,
        "weeks": weeks,
        "logged_days": logged_days,
        "years": list(range(first_year, max(current.year + 1, year) + 1)),
        "months": [(number, date(2000, number, 1).strftime("%B")) for number in range(1, 13)],
    })


@login_required
def food_search(request: HtmxHttpRequest, day: date, section: Section) -> HttpResponse:
    query = request.GET.get("q", "").strip()
    if query:
        food_items = list(FoodItem.objects.search(query)[:SEARCH_LIMIT])
    else:
        food_items = services.recent_food_items(request.user)
    context = {
        "day": day,
        "section": section,
        "query": query,
        "food_items": food_items,
        "estimator": get_nutrition_estimator(),
    }
    if request.htmx and request.htmx.target == "diary-food-results":
        return render(request, "diary/food_results.htmx", context)
    return render(request, "diary/food_search.htmx", context)


@login_required
@require_POST
def add_food(request: HtmxHttpRequest, day: date, section: Section) -> HttpResponse:
    food_item = get_object_or_404(FoodItem, pk=request.POST.get("food_item"))
    services.add_food(request.user, day, section, food_item)
    return render_section(request, day, section, closeSheet=True, toast=f"Added {food_item.title}")


@login_required
def new_food(request: HtmxHttpRequest, day: date, section: Section) -> HttpResponse:
    """
    Creates a food that could not be found and logs it right away. Offers to estimate its nutrition.
    """
    title = request.GET.get("title", "").strip()
    form = food_item_form(request, initial={"title": title})
    if request.method == "POST" and form.is_valid():
        food_item = form.save(user=request.user)
        services.add_food(request.user, day, section, food_item)
        return render_section(request, day, section, closeSheet=True, toast=f"Added {food_item.title}")
    estimator = get_nutrition_estimator()
    response = render(request, "diary/new_food.htmx", {
        "day": day,
        "section": section,
        "form": form,
        "estimator": estimator,
        "auto_estimate": request.method == "GET" and bool(title) and estimator.is_available(),
    })
    if request.method == "POST":
        # Invalid: show the form again instead of replacing the section
        response = reswap(retarget(response, "#sheet-body"), "innerHTML")
    return response


@login_required
@require_POST
def copy_section(request: HtmxHttpRequest, day: date, section: Section) -> HttpResponse:
    to_day = parse_day(request.POST.get("to"))
    try:
        to_section = Section(request.POST.get("to_section") or section)
    except ValueError:
        to_section = section
    if to_day is None or (to_day == day and to_section == section):
        return trigger(HttpResponse(status=204), toast="Pick another day or meal to copy to")
    count = services.copy_section(request.user, day, section, to_day, to_section)
    noun = "item" if count == 1 else "items"
    label = short_day_label(to_day)
    if label in ("Today", "Yesterday", "Tomorrow"):
        label = label.lower()
    toast = f"Copied {count} {noun} to {to_section.label.lower()} {label}"
    if to_day == day:
        # The target meal is on screen, behind the sheet
        response = render(request, "diary/copy_update.htmx", {
            "day": day,
            "section": services.get_diary_section(request.user, day, to_section),
            "diary_day": services.get_diary_day(request.user, day),
        })
    else:
        response = HttpResponse(status=204)
    return trigger(response, closeSheet=True, toast=toast)


@login_required
def recipe_search(request: HtmxHttpRequest, day: date, section: Section) -> HttpResponse:
    query = request.GET.get("q", "").strip()
    context = {
        "day": day,
        "section": section,
        "query": query,
        "recipes": Recipe.objects.search(query).prefetch_related("recipe_ingredients__food_item")[:SEARCH_LIMIT],
        "meal_recipe": MealRecipe.objects.filter(user=request.user, day=day, section=section)
                                         .select_related("recipe").first(),
    }
    if request.htmx and request.htmx.target == "diary-recipe-results":
        return render(request, "diary/recipe_results.htmx", context)
    return render(request, "diary/recipe_search.htmx", context)


@login_required
@require_POST
def add_recipe(request: HtmxHttpRequest, day: date, section: Section) -> HttpResponse:
    recipe = get_object_or_404(Recipe, pk=request.POST.get("recipe"))
    services.add_recipe(request.user, day, section, recipe)
    return render_section(request, day, section, closeSheet=True, toast=f"Added {recipe.title}")


@login_required
def clear_section(request: HtmxHttpRequest, day: date, section: Section) -> HttpResponse:
    if request.method == "POST":
        count = services.clear_section(request.user, day, section)
        noun = "item" if count == 1 else "items"
        return render_section(request, day, section, closeSheet=True, toast=f"Cleared {count} {noun}")
    return render(request, "diary/clear.htmx", {
        "day": day,
        "section": services.get_diary_section(request.user, day, section),
    })


@login_required
def log_grams(request: HtmxHttpRequest, log_id: int) -> HttpResponse:
    log = get_object_or_404(FoodLog, pk=log_id, user=request.user)
    if request.method == "POST":
        form = GramsForm(request.POST)
        if form.is_valid():
            log.grams = form.cleaned_data["grams"]
            log.save(update_fields=["grams", "updated_at"])
        return render_section(request, log.day, Section(log.section))
    return render(request, "diary/log_grams.htmx", {"log": log})


@login_required
@require_POST
def delete_log(request: HtmxHttpRequest, log_id: int) -> HttpResponse:
    log = get_object_or_404(FoodLog, pk=log_id, user=request.user)
    log.delete()
    return render_section(request, log.day, Section(log.section), toast=f"Deleted {log.food_item.title}")
