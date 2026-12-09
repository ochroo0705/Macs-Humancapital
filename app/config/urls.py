from api.main import api
from django.urls import path

from config.errors import json_403, json_404, json_500

# Only the API is served by Django. The pages are React (the front server); Django errors are JSON (config.errors).
urlpatterns = [
    path("api/v1/", api.urls),
    path("api/autoservice/", include("autoservice.urls")),
    path("employees/", include("employees.urls")),
    path("apply/", include("employees.urls_apply")),
    path("assistant/", include("assistant.urls")),
    path("leave/", include("leave.urls")),
    path("checklists/", include("checklists.urls")),
    path("recruitment/", include("recruitment.urls")),
    path("lists/", include("lists.urls")),
    path("reports/", include("reports.urls")),
    path("logs/", include("logs.urls")),
    path("i18n/", include("django.conf.urls.i18n")),  # language switcher
    path("admin/", admin.site.urls),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)


handler403 = json_403
handler404 = json_404
handler500 = json_500
