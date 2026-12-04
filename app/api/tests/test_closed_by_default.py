import re

import pytest
from django.conf import settings
from django.test import Client

from api.main import api

# The only operations that answer an anonymous caller. Each one says `auth=None` in its own code.
ALLOWED = {
    ("/api/v1/auth/csrf", "get"),
    ("/api/v1/auth/login", "post"),
    ("/api/v1/meta", "get"),
    # The company logo: the sign-in and public welcome pages show it before anyone is signed in.
    ("/api/v1/company/logo", "get"),
}
if "welcome" in settings.INSTALLED_APPS:
    ALLOWED.add(("/api/v1/welcome/demo-requests", "post"))
# Anonymous by design, with a path parameter (the token of the public employee form). They are checked with a fake
# token below, so they are not skipped. Any other operation with a path parameter is still skipped as before.
PUBLIC_BY_DESIGN = {
    ("/api/v1/apply/{token}", "get"),
    ("/api/v1/apply/{token}/draft", "post"),
    ("/api/v1/apply/{token}/submit", "post"),
}
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}
PATH_PARAM = re.compile(r"\{[^}]+\}")


def _operations() -> list[tuple[str, str]]:
    schema = api.get_openapi_schema()
    found: list[tuple[str, str]] = []
    for path, item in schema["paths"].items():
        for method in item:
            if method in HTTP_METHODS:
                found.append((path, method))  # schema paths already carry the /api/v1 prefix
    return found


def test_closed_by_default_lists_logo_as_public() -> None:
    # The logo is the one open GET of the company area: it must be in the schema, and listed as public here.
    operations = set(_operations())
    assert ("/api/v1/company/logo", "get") in operations
    assert ("/api/v1/company/logo", "get") in ALLOWED
    assert ("/api/v1/company", "get") not in ALLOWED  # the figures page stays behind a login


def test_schema_has_operations() -> None:
    # Guards the walk below: an empty schema would make the closed-by-default test pass for nothing,
    # and an allow-list entry that no longer exists in the schema would be a stale rule.
    operations = set(_operations())
    assert ALLOWED <= operations
    assert PUBLIC_BY_DESIGN <= operations
    assert len(operations) > len(ALLOWED)


@pytest.mark.django_db
@pytest.mark.parametrize(("path", "method"), sorted(_operations()))
def test_anonymous_refused_unless_allowed(path: str, method: str) -> None:
    client = Client()  # default client: no CSRF enforcement, so a 401 can only come from auth
    if (path, method) in PUBLIC_BY_DESIGN:
        # A fake token: the answer is the unknown-token 404 (or 429 after too many tries), never a login refusal.
        concrete = path.replace("{token}", "fake-token-for-the-guard")
        response = client.generic(method.upper(), concrete, content_type="application/json")
        assert response.status_code != 401, f"{method.upper()} {path} must stay open to anonymous callers"
        return
    if PATH_PARAM.search(path):
        pytest.skip(f"{method.upper()} {path} has path parameters; add a concrete case when one exists")

    response = client.generic(method.upper(), path, content_type="application/json")

    if (path, method) in ALLOWED:
        assert response.status_code != 401, f"{method.upper()} {path} must stay open to anonymous callers"
    else:
        message = f"{method.upper()} {path} answered {response.status_code} to an anonymous caller"
        assert response.status_code == 401, message
