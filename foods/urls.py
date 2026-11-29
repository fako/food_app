from django.urls import path

from foods import views


app_name = "foods"

urlpatterns = [
    path("", views.index, name="index"),
    path("new/", views.create, name="create"),
    path("estimate/", views.estimate, name="estimate"),
    path("<slug:slug>/", views.detail, name="detail"),
    path("<slug:slug>/delete/", views.delete, name="delete"),
]
