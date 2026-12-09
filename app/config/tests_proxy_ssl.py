"""request.is_secure() follows the proxy header named in SECURE_PROXY_SSL_HEADER, not any other one."""

from django.http import HttpRequest
from django.test import RequestFactory, override_settings


@override_settings(SECURE_PROXY_SSL_HEADER=("HTTP_X_HC_FORWARDED_PROTO", "https"))
def test_gateway_marker_makes_request_secure() -> None:
    request: HttpRequest = RequestFactory().get("/", HTTP_X_HC_FORWARDED_PROTO="https", HTTP_X_FORWARDED_PROTO="http")

    assert request.is_secure() is True


@override_settings(SECURE_PROXY_SSL_HEADER=("HTTP_X_HC_FORWARDED_PROTO", "https"))
def test_missing_gateway_marker_is_not_secure() -> None:
    request: HttpRequest = RequestFactory().get("/", HTTP_X_FORWARDED_PROTO="https")

    assert request.is_secure() is False
