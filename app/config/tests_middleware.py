"""The middleware list: no URL-name view gate and no per-request language detection (the Django side only serves /api/v1/)."""

from django.conf import settings


def test_middleware_list_has_no_view_gate_or_language_detection() -> None:
    assert "accounts.modules.ModuleGateMiddleware" not in settings.MIDDLEWARE
    assert "config.middleware.DefaultLanguageMiddleware" not in settings.MIDDLEWARE
