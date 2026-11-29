from django.contrib import admin

from weights.models import WeightLog


@admin.register(WeightLog)
class WeightLogAdmin(admin.ModelAdmin):
    list_display = ("day", "weight", "user")
    list_filter = ("user",)
    date_hierarchy = "day"
