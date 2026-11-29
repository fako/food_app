from django.contrib import admin

from diary.models import FoodLog, MealRecipe, NutritionGoal


@admin.register(FoodLog)
class FoodLogAdmin(admin.ModelAdmin):
    list_display = ("day", "section", "food_item", "grams", "user", "recipe")
    list_filter = ("section", "user")
    date_hierarchy = "day"
    raw_id_fields = ("food_item", "recipe")


@admin.register(MealRecipe)
class MealRecipeAdmin(admin.ModelAdmin):
    list_display = ("day", "section", "recipe", "user")
    date_hierarchy = "day"


@admin.register(NutritionGoal)
class NutritionGoalAdmin(admin.ModelAdmin):
    list_display = ("user", "calories", "carbs", "fat", "protein")
