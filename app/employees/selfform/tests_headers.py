"""The public form's headers (employees/selfform/middleware.py): under /api/v1/apply/ every response is no-store with a
same-origin Referrer-Policy; other API paths do not get them."""

from typing import Any

import pytest
from django.core.cache import cache

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _fresh_throttle() -> None:
    cache.clear()


def test_apply_api_response_has_no_store_and_same_origin_referrer(client: Any) -> None:
    response = client.get("/api/v1/apply/no-such-token")

    assert response.status_code == 404
    assert response["Cache-Control"] == "no-store"
    assert response["Referrer-Policy"] == "same-origin"


def test_other_api_paths_do_not_get_the_apply_headers(client: Any) -> None:
    # same-origin is also Django's global SECURE_REFERRER_POLICY, so only no-store tells the two apart here.
    response = client.get("/api/v1/auth/csrf")

    assert "no-store" not in response.get("Cache-Control", "")
