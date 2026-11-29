from django.db.models import ProtectedError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from common.htmx import HtmxHttpRequest, login_required, render_htmx
from common.http import htmx_redirect, stay_in_history, trigger
from foods.forms import FoodItemForm, food_item_form
from foods.models import FoodItem
from foods.nutrition import NutritionEstimateError, get_nutrition_estimator


SEARCH_LIMIT = 50


@login_required
def index(request: HtmxHttpRequest) -> HttpResponse:
    query = request.GET.get("q", "").strip()
    context = {
        "query": query,
        "food_items": FoodItem.objects.search(query)[:SEARCH_LIMIT],
    }
    if request.htmx and request.htmx.target == "food-results":
        return render(request, "foods/results.htmx", context)
    return render_htmx(request, "foods/index.htmx", context)


@login_required
def create(request: HtmxHttpRequest) -> HttpResponse:
    form = food_item_form(request, initial={"title": request.GET.get("title", "")})
    if request.method == "POST" and form.is_valid():
        food_item = form.save(user=request.user)
        return htmx_redirect(request, f"/foods/{food_item.slug}/", toast=f"Added {food_item.title}")
    return render_htmx(request, "foods/form.htmx", {
        "form": form,
        "food_item": None,
        "estimator": get_nutrition_estimator(),
    })


@login_required
def detail(request: HtmxHttpRequest, slug: str) -> HttpResponse:
    food_item = get_object_or_404(FoodItem, slug=slug)
    form = food_item_form(request, instance=food_item)
    saved = None
    if request.method == "POST" and form.is_valid():
        food_item = form.save(user=request.user)
        saved = "Verified" if form.verify else "Saved"
        form = FoodItemForm(instance=food_item)
    response = render_htmx(request, "foods/form.htmx", {
        "form": form,
        "food_item": food_item,
        "estimator": get_nutrition_estimator(),
    })
    if request.method == "POST":
        response = stay_in_history(request, response)
    return trigger(response, toast=saved)


@login_required
@require_POST
def estimate(request: HtmxHttpRequest) -> HttpResponse:
    """
    Fills in the nutrient fields of a food form with an estimate. Returns the nutrient fields only.
    """
    form = FoodItemForm(request.POST)
    estimator = get_nutrition_estimator()
    error = None
    title = request.POST.get("title", "")
    try:
        form = form.apply_estimate(estimator.estimate(title))
    except NutritionEstimateError as exception:
        error = str(exception)
        # Unbound, so the fields the user did not fill in yet don't show "required" errors
        form = FoodItemForm(initial=request.POST.dict())
    return render(request, "foods/nutrient_fields.htmx", {
        "form": form,
        "estimator": estimator,
        "estimate_error": error,
        "just_estimated": error is None,
    })


@login_required
def delete(request: HtmxHttpRequest, slug: str) -> HttpResponse:
    food_item = get_object_or_404(FoodItem, slug=slug)
    error = None
    if request.method == "POST":
        try:
            title = food_item.title
            food_item.delete()
            return htmx_redirect(request, "/foods/", closeSheet=True, toast=f"Deleted {title}")
        except ProtectedError:
            error = "This food is used in the diary or in recipes, so it can't be deleted."
    return render(request, "foods/delete.htmx", {
        "food_item": food_item,
        "log_count": food_item.food_logs.count(),
        "recipe_count": food_item.recipe_ingredients.values("recipe").distinct().count(),
        "error": error,
    })
