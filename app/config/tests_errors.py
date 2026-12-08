"""Error responses are JSON only: the Django error pages (403/404/500.html) are gone (P5 Task 12)."""

import json

from django.http import HttpRequest, JsonResponse
from django.test import Client, RequestFactory, SimpleTestCase, override_settings
from django.urls import path

from config import errors


def _boom(request: HttpRequest) -> JsonResponse:
    raise RuntimeError("deliberate failure for the 500 test")


# A small URL conf of this module: the handlers are the ones the project uses, the view raises on purpose.
urlpatterns = [path("boom/", _boom)]
handler403 = errors.json_403
handler404 = errors.json_404
handler500 = errors.json_500


class ErrorHandlerUnitTests(SimpleTestCase):
    def setUp(self) -> None:
        self.request = RequestFactory().get("/anything/")

    def test_json_404_body_and_status(self) -> None:
        response = errors.json_404(self.request, exception=None)
        assert isinstance(response, JsonResponse)
        assert response.status_code == 404
        assert json.loads(response.content) == {"detail": "Not found"}

    def test_json_403_body_and_status(self) -> None:
        response = errors.json_403(self.request, exception=PermissionError("no"))
        assert isinstance(response, JsonResponse)
        assert response.status_code == 403
        assert json.loads(response.content) == {"detail": "Forbidden"}

    def test_json_500_takes_only_the_request(self) -> None:
        response = errors.json_500(self.request)
        assert isinstance(response, JsonResponse)
        assert response.status_code == 500
        assert json.loads(response.content) == {"detail": "Server error"}


@override_settings(ROOT_URLCONF="config.tests_errors")
class ErrorResponseThroughTheStackTests(SimpleTestCase):
    def test_raising_view_gives_500_json(self) -> None:
        client = Client(raise_request_exception=False)
        response = client.get("/boom/")
        assert response.status_code == 500
        assert response["Content-Type"].startswith("application/json")
        assert response.json() == {"detail": "Server error"}

    def test_unknown_path_gives_404_json(self) -> None:
        client = Client(raise_request_exception=False)
        response = client.get("/nope/")
        assert response.status_code == 404
        assert response["Content-Type"].startswith("application/json")
        assert response.json() == {"detail": "Not found"}


class ProjectUrlConfTests(SimpleTestCase):
    def test_project_handlers_are_the_json_ones(self) -> None:
        from config import urls

        assert urls.handler403 is errors.json_403
        assert urls.handler404 is errors.json_404
        assert urls.handler500 is errors.json_500

    def test_unknown_path_on_the_real_site_is_404_json(self) -> None:
        response = Client(raise_request_exception=False).get("/nope/")
        assert response.status_code == 404
        assert response.json() == {"detail": "Not found"}

    def test_django_login_path_is_gone(self) -> None:
        # React owns /login/ at the front server; Django no longer serves a page there.
        response = Client(raise_request_exception=False).get("/login/")
        assert response.status_code == 404
        assert response.json() == {"detail": "Not found"}

    def test_only_the_api_is_routed(self) -> None:
        from config import urls

        routes = [str(p.pattern) for p in urls.urlpatterns]
        assert routes == ["api/v1/"]
