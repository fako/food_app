from django.urls import path

from diary import views


app_name = "diary"

urlpatterns = [
    path("", views.day_view, name="today"),
    path("calendar/", views.calendar, name="calendar"),
    path("logs/<int:log_id>/grams/", views.log_grams, name="log-grams"),
    path("logs/<int:log_id>/delete/", views.delete_log, name="log-delete"),
    path("<day:day>/", views.day_view, name="day"),
    path("<day:day>/budget/", views.budget, name="budget"),
    path("<day:day>/goals/", views.goals, name="goals"),
    path("<day:day>/<section:section>/foods/", views.food_search, name="food-search"),
    path("<day:day>/<section:section>/add/", views.add_food, name="add-food"),
    path("<day:day>/<section:section>/new-food/", views.new_food, name="new-food"),
    path("<day:day>/<section:section>/copy/", views.copy_section, name="copy"),
    path("<day:day>/<section:section>/recipes/", views.recipe_search, name="recipe-search"),
    path("<day:day>/<section:section>/recipe/", views.add_recipe, name="add-recipe"),
    path("<day:day>/<section:section>/clear/", views.clear_section, name="clear"),
]
