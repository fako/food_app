from django.contrib import admin

from recipes.models import Recipe, RecipeIngredient


class RecipeIngredientInline(admin.TabularInline):
    model = RecipeIngredient
    raw_id_fields = ("food_item",)
    extra = 0


@admin.register(Recipe)
class RecipeAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "updated_at")
    list_filter = ("owner",)
    raw_id_fields = ("owner",)
    search_fields = ("title",)
    inlines = [RecipeIngredientInline]
    readonly_fields = ("created_at", "updated_at")
