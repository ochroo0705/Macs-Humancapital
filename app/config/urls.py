from api.main import api
from django.urls import path

from config.errors import json_403, json_404, json_500

# Only the API is served by Django. The pages are React (the front server); Django errors are JSON (config.errors).
urlpatterns = [
    path("api/v1/", api.urls),
]

handler403 = json_403
handler404 = json_404
handler500 = json_500
