from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST
from django_htmx.http import reswap, retarget

from common.htmx import HtmxHttpRequest, login_required, render_htmx
from common.http import htmx_redirect, stay_in_history, trigger
from diary.forms import GramsForm
from foods.forms import food_item_form
from foods.models import FoodItem
from recipes.forms import RecipeForm
from recipes.models import Recipe, RecipeIngredient


SEARCH_LIMIT = 50


def render_ingredients(request: HtmxHttpRequest, recipe: Recipe, **events: object) -> HttpResponse:
    response = render(request, "recipes/ingredients.htmx", {"recipe": recipe})
    return trigger(response, **events)


@login_required
def index(request: HtmxHttpRequest) -> HttpResponse:
    query = request.GET.get("q", "").strip()
    context = {
        "query": query,
        "recipes": Recipe.objects.owned_by(request.user).search(query)
                                 .prefetch_related("recipe_ingredients__food_item")[:SEARCH_LIMIT],
    }
    if request.htmx and request.htmx.target == "recipe-results":
        return render(request, "recipes/results.htmx", context)
    return render_htmx(request, "recipes/index.htmx", context)


@login_required
def create(request: HtmxHttpRequest) -> HttpResponse:
    form = RecipeForm(request.POST or None, instance=Recipe(owner=request.user),
                      initial={"title": request.GET.get("title", "")})
    if request.method == "POST" and form.is_valid():
        recipe = form.save()
        return htmx_redirect(request, f"/recipes/{recipe.slug}/", toast="Recipe created, now add its ingredients")
    return render_htmx(request, "recipes/create.htmx", {"form": form})


@login_required
def detail(request: HtmxHttpRequest, slug: str) -> HttpResponse:
    recipe = get_object_or_404(Recipe, owner=request.user, slug=slug)
    form = RecipeForm(request.POST or None, instance=recipe)
    saved = False
    if request.method == "POST" and form.is_valid():
        recipe = form.save()
        saved = True
    response = render_htmx(request, "recipes/detail.htmx", {"recipe": recipe, "form": form})
    if request.method == "POST":
        response = stay_in_history(request, response)
    return trigger(response, toast="Saved" if saved else None)


@login_required
def delete(request: HtmxHttpRequest, slug: str) -> HttpResponse:
    recipe = get_object_or_404(Recipe, owner=request.user, slug=slug)
    if request.method == "POST":
        recipe.delete()
        return htmx_redirect(request, "/recipes/", closeSheet=True, toast=f"Deleted {recipe.title}")
    return render(request, "recipes/delete.htmx", {"recipe": recipe})


@login_required
def ingredient_search(request: HtmxHttpRequest, slug: str) -> HttpResponse:
    recipe = get_object_or_404(Recipe, owner=request.user, slug=slug)
    query = request.GET.get("q", "").strip()
    context = {
        "recipe": recipe,
        "query": query,
        "food_items": FoodItem.objects.owned_by(request.user).search(query)[:SEARCH_LIMIT] if query else [],
    }
    if request.htmx and request.htmx.target == "recipe-food-results":
        return render(request, "recipes/ingredient_results.htmx", context)
    return render(request, "recipes/ingredient_search.htmx", context)


@login_required
@require_POST
def add_ingredient(request: HtmxHttpRequest, slug: str) -> HttpResponse:
    recipe = get_object_or_404(Recipe, owner=request.user, slug=slug)
    food_item = get_object_or_404(FoodItem, owner=request.user, pk=request.POST.get("food_item"))
    _, created = RecipeIngredient.objects.get_or_create(recipe=recipe, food_item=food_item,
                                                        defaults={"grams": food_item.default_quantity})
    message = f"Added {food_item.title}" if created else f"{food_item.title} is in the recipe already"
    return render_ingredients(request, recipe, closeSheet=True, toast=message)


@login_required
def new_ingredient(request: HtmxHttpRequest, slug: str) -> HttpResponse:
    """
    Creates a food that could not be found and adds it to the recipe.
    """
    recipe = get_object_or_404(Recipe, owner=request.user, slug=slug)
    title = request.GET.get("title", "").strip()
    form = food_item_form(request, initial={"title": title})
    if request.method == "POST" and form.is_valid():
        food_item = form.save(user=request.user)
        RecipeIngredient.objects.get_or_create(recipe=recipe, food_item=food_item,
                                               defaults={"grams": food_item.default_quantity})
        return render_ingredients(request, recipe, closeSheet=True, toast=f"Added {food_item.title}")
    response = render(request, "recipes/new_ingredient.htmx", {
        "recipe": recipe,
        "form": form,
    })
    if request.method == "POST":
        response = reswap(retarget(response, "#sheet-body"), "innerHTML")
    return response


@login_required
def ingredient_grams(request: HtmxHttpRequest, ingredient_id: int) -> HttpResponse:
    ingredient = get_object_or_404(RecipeIngredient.objects.select_related("recipe"), recipe__owner=request.user,
                                   pk=ingredient_id)
    if request.method == "POST":
        form = GramsForm(request.POST)
        if form.is_valid():
            ingredient.grams = form.cleaned_data["grams"]
            ingredient.save(update_fields=["grams"])
            ingredient.recipe.save(update_fields=["updated_at"])
        return render_ingredients(request, ingredient.recipe)
    return render(request, "recipes/ingredient_grams.htmx", {"ingredient": ingredient})


@login_required
@require_POST
def delete_ingredient(request: HtmxHttpRequest, ingredient_id: int) -> HttpResponse:
    ingredient = get_object_or_404(RecipeIngredient.objects.select_related("recipe", "food_item"),
                                   recipe__owner=request.user, pk=ingredient_id)
    ingredient.delete()
    return render_ingredients(request, ingredient.recipe, toast=f"Removed {ingredient.food_item.title}")
