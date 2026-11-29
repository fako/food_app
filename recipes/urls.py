from django.urls import path

from recipes import views


app_name = "recipes"

urlpatterns = [
    path("", views.index, name="index"),
    path("new/", views.create, name="create"),
    path("ingredients/<int:ingredient_id>/grams/", views.ingredient_grams, name="ingredient-grams"),
    path("ingredients/<int:ingredient_id>/delete/", views.delete_ingredient, name="ingredient-delete"),
    path("<slug:slug>/", views.detail, name="detail"),
    path("<slug:slug>/delete/", views.delete, name="delete"),
    path("<slug:slug>/ingredients/", views.ingredient_search, name="ingredient-search"),
    path("<slug:slug>/ingredients/add/", views.add_ingredient, name="ingredient-add"),
    path("<slug:slug>/ingredients/new-food/", views.new_ingredient, name="ingredient-new-food"),
]
