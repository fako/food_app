from django.conf import settings
from django.contrib import admin
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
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
    path("diary/", include("diary.urls")),
    path("weight/", include("weights.urls")),
    path("foods/", include("foods.urls")),
    path("recipes/", include("recipes.urls")),
    path("admin/", admin.site.urls),
]

if settings.DEBUG:
    # The web runtime is uvicorn, which does not serve static files itself. On a hub (DEBUG) Django serves them.
    urlpatterns += staticfiles_urlpatterns()
