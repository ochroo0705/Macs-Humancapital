# ruff: noqa: F403, F405 - this module is config.settings with a few names replaced
"""Settings that start only the Online Auto Service API (app/autoservice), without the HR apps.

Why: the HR apps need packages (macs-sql-mcp for sqlcore) that a machine serving only the auto-service API may not
have, and the API does not use them. Everything else comes from config.settings: database, secrets, HUR_*, caches.

  Run   cd app && python manage.py runserver 8010 --noreload --settings=config.settings_autoservice
        (or set the variable first - cmd: set DJANGO_SETTINGS_MODULE=...; PowerShell: $env:DJANGO_SETTINGS_MODULE="..."
        - PowerShell's `set` is Set-Variable and does not reach Python)
  Test  cd app && python -m pytest autoservice --ds=config.settings_autoservice --noconftest
        -p autoservice.tests.standalone

With the full config.settings nothing changes: /api/autoservice/ is served by the same process as the HR app.
"""

from config.settings import *

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "autoservice",
]
MIDDLEWARE: list[str] = []
ROOT_URLCONF = "config.urls_autoservice"

# The accounts *app* wires audit trails to every HR model, so it cannot start alone. The API keeps its own tokens
# and needs no user model of its own; Django's default one stands in.
AUTH_USER_MODEL = "auth.User"

# accounts.login_throttle (used by the sign-in) asks accounts.middleware.client_ip for the caller's address, and that
# module pulls in the HR models. This is the same rule without them: the last value of the trusted proxy header
# (AUDIT_TRUSTED_PROXY_HEADER) when one is set, else the socket address; None when it is not a valid IP.
import ipaddress  # noqa: E402
import sys  # noqa: E402
import types  # noqa: E402


def _client_ip(request):  # type: ignore[no-untyped-def]
    if AUDIT_TRUSTED_PROXY_HEADER:
        value = request.META.get(AUDIT_TRUSTED_PROXY_HEADER, "").split(",")[-1].strip()
    else:
        value = request.META.get("REMOTE_ADDR", "").strip()
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


_middleware = types.ModuleType("accounts.middleware")
_middleware.client_ip = _client_ip  # type: ignore[attr-defined]
sys.modules.setdefault("accounts.middleware", _middleware)
