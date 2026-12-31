from django.contrib import admin
from django.urls import include, path, register_converter

from common import views as common_views
from common.converters import DayConverter
from diary.converters import SectionConverter


register_converter(DayConverter, "day")
register_converter(SectionConverter, "section")


urlpatterns = [
    path("", common_views.home, name="home"),
    path("login/", common_views.login, name="login"),
    path("logout/", common_views.logout, name="logout"),
    path("manifest.webmanifest", common_views.manifest, name="manifest"),
    path("version/", common_views.version, name="version"),
    path("favicon.ico", common_views.favicon, name="favicon"),
    path("diary/", include("diary.urls")),
    path("weight/", include("weights.urls")),
    path("foods/", include("foods.urls")),
    path("recipes/", include("recipes.urls")),
    path("admin/", admin.site.urls),
]
