from django.contrib import admin

from foods.models import FoodItem, Shop


@admin.register(Shop)
class ShopAdmin(admin.ModelAdmin):
    list_display = ("title", "slug", "updated_at")
    search_fields = ("title",)
    prepopulated_fields = {"slug": ("title",)}


@admin.register(FoodItem)
class FoodItemAdmin(admin.ModelAdmin):
    list_display = ("title", "calories", "carbs", "fat", "protein", "is_estimated", "updated_at")
    list_filter = ("is_estimated",)
    search_fields = ("title",)
    readonly_fields = ("created_at", "updated_at")
