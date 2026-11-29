from django.urls import path

from weights import views


app_name = "weights"

urlpatterns = [
    path("", views.index, name="index"),
    path("add/", views.add, name="add"),
]
