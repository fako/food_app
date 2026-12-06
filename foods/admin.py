from django.contrib import admin

from foods.models import FoodItem, Shop


@admin.register(Shop)
class ShopAdmin(admin.ModelAdmin):
    list_display = ("title", "slug", "updated_at")
    search_fields = ("title",)
    prepopulated_fields = {"slug": ("title",)}


@admin.register(FoodItem)
class FoodItemAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "default_quantity", "calories", "carbs", "fat", "protein", "verified_at",
                    "updated_at")
    list_filter = (("verified_at", admin.EmptyFieldListFilter), "owner")
    raw_id_fields = ("owner", "verified_by")
    search_fields = ("title",)
    readonly_fields = ("created_at", "updated_at")
