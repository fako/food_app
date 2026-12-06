from django.conf import settings
from django.db import models

from common.slugs import unique_slug
from foods.models import FoodItem, Shop
from foods.nutrients import Nutrients


class RecipeQuerySet(models.QuerySet):

    def owned_by(self, user) -> "RecipeQuerySet":
        return self.filter(owner=user)

    def search(self, query: str) -> "RecipeQuerySet":
        queryset = self
        for word in query.split():
            queryset = queryset.filter(title__icontains=word)
        return queryset.order_by("title")


class Recipe(models.Model):
    """
    A list of ingredients with their grams. Every recipe belongs to one user and only that user sees it. Its
    ingredients are foods of that same user. Slugs are unique per owner.
    """
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recipes")
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=200, db_index=False)
    instructions = models.TextField(blank=True)
    shop = models.ForeignKey(Shop, null=True, blank=True, on_delete=models.SET_NULL, related_name="recipes")
    ingredients = models.ManyToManyField(FoodItem, through="RecipeIngredient", related_name="recipes")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = RecipeQuerySet.as_manager()

    class Meta:
        ordering = ["title"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "slug"], name="unique_recipe_slug_per_owner"),
        ]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = unique_slug(Recipe, self.title, instance=self, reserved=("new", "ingredients"),
                                    scope={"owner_id": self.owner_id})
        super().save(*args, **kwargs)

    def ingredient_list(self) -> list["RecipeIngredient"]:
        """
        The ingredients by title. Uses prefetch_related("recipe_ingredients__food_item") when that was done.
        """
        if "recipe_ingredients" in getattr(self, "_prefetched_objects_cache", {}):
            ingredients = list(self.recipe_ingredients.all())
        else:
            ingredients = list(self.recipe_ingredients.select_related("food_item"))
        return sorted(ingredients, key=lambda ingredient: ingredient.food_item.title.lower())

    @property
    def nutrients(self) -> Nutrients:
        return Nutrients.total(ingredient.nutrients for ingredient in self.ingredient_list())


class RecipeIngredient(models.Model):
    """
    The amount of a food item in a recipe. A food item appears in a recipe at most once.
    """
    recipe = models.ForeignKey(Recipe, on_delete=models.CASCADE, related_name="recipe_ingredients")
    food_item = models.ForeignKey(FoodItem, on_delete=models.PROTECT, related_name="recipe_ingredients")
    grams = models.FloatField(default=100)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["recipe", "food_item"], name="unique_recipe_ingredient"),
        ]

    def __str__(self) -> str:
        return f"{self.grams:g} g {self.food_item}"

    @property
    def nutrients(self) -> Nutrients:
        return self.food_item.nutrients(self.grams)
