"""URLs of config.settings_autoservice: only the Online Auto Service API."""

from django.urls import include, path

urlpatterns = [path("api/autoservice/", include("autoservice.urls"))]
