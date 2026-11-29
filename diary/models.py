from django.conf import settings
from django.db import models

from foods.models import FoodItem
from foods.nutrients import Nutrients
from recipes.models import Recipe


class Section(models.TextChoices):
    BREAKFAST = "breakfast", "Breakfast"
    LUNCH = "lunch", "Lunch"
    DINNER = "dinner", "Dinner"
    SNACKS = "snacks", "Snacks"


class FoodLog(models.Model):
    """
    An amount of a food item eaten during a meal (section) on a day.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="food_logs")
    day = models.DateField()
    section = models.CharField(max_length=20, choices=Section.choices)
    grams = models.PositiveIntegerField(default=100)
    food_item = models.ForeignKey(FoodItem, on_delete=models.PROTECT, related_name="food_logs")
    # The recipe this log was copied from, if any. Editing the log never changes the recipe.
    recipe = models.ForeignKey(Recipe, null=True, blank=True, on_delete=models.SET_NULL, related_name="food_logs")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["user", "day"]),
        ]

    def __str__(self) -> str:
        return f"{self.day} {self.section}: {self.grams} g {self.food_item}"

    @property
    def nutrients(self) -> Nutrients:
        return self.food_item.nutrients(self.grams)


class MealRecipe(models.Model):
    """
    The recipe that was added to a meal (section) on a day. A meal has at most one recipe.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="meal_recipes")
    day = models.DateField()
    section = models.CharField(max_length=20, choices=Section.choices)
    recipe = models.ForeignKey(Recipe, on_delete=models.CASCADE, related_name="meal_recipes")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "day", "section"], name="unique_meal_recipe"),
        ]

    def __str__(self) -> str:
        return f"{self.day} {self.section}: {self.recipe}"


class NutritionGoal(models.Model):
    """
    Daily goals that the diary budgets are measured against.
    """
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="nutrition_goal")
    calories = models.PositiveIntegerField(default=2000, help_text="kcal per day")
    carbs = models.PositiveIntegerField(default=250, help_text="gram per day")
    fat = models.PositiveIntegerField(default=70, help_text="gram per day")
    protein = models.PositiveIntegerField(default=100, help_text="gram per day")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.user}: {self.calories} kcal"

    @classmethod
    def for_user(cls, user) -> "NutritionGoal":
        goal, _ = cls.objects.get_or_create(user=user)
        return goal
