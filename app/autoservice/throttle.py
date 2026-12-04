"""Sign-in counters for the auto-service API: accounts.login_throttle, counted per visitor and per account.

The web app signs users in from its own server, so every request reaches this API from one IP. Counted by that IP,
20 wrong passwords from anyone would lock every web user out for 15 minutes. The web app's server therefore sends the
visitor's IP (CLIENT_IP_HEADER) with a shared secret (SECRET_HEADER = settings.AUTOSERVICE_PROXY_SECRET); with the
right secret that IP is counted instead. Without it (setting empty, wrong or missing secret) nothing changes.

A forwarded IP is only as honest as the web app's server, and a visitor who can rotate IPs escapes the per-IP limits,
so one account also has a limit over all IPs together (ACCOUNT_LIMIT per window). That limit can lock one account out
on purpose; it is the price of not letting a password be guessed from many addresses. It is not cleared by a good
sign-in (that would hand a guesser a fresh allowance every time the owner signs in); it runs out with the window.
"""

import hashlib
import hmac
import ipaddress

from accounts import login_throttle
from django.conf import settings
from django.core.cache import caches
from django.http import HttpRequest

CLIENT_IP_HEADER = "X-Autoservice-Client-IP"
SECRET_HEADER = "X-Autoservice-Proxy-Secret"  # noqa: S105 - a header name, not a secret
ACCOUNT_LIMIT = 30
LOCK_MESSAGE = login_throttle.LOCK_MESSAGE


def caller_ip(request: HttpRequest) -> str | None:
    """The visitor's IP sent by the web app's server, or None when the secret does not match or the IP is invalid."""
    secret = settings.AUTOSERVICE_PROXY_SECRET
    sent = request.headers.get(SECRET_HEADER, "")
    if not secret or not sent or not hmac.compare_digest(sent.encode(), secret.encode()):
        return None
    try:
        return str(ipaddress.ip_address(request.headers.get(CLIENT_IP_HEADER, "").strip()))
    except ValueError:
        return None


def _account_key(username: str) -> str:
    name = username.strip().lower()[:150]
    return "autoservice-account-throttle:" + hashlib.sha256(name.encode()).hexdigest()


def is_locked(request: HttpRequest, username: str) -> bool:
    if login_throttle.is_locked(request, username, ip=caller_ip(request)):
        return True
    failures: int = caches[login_throttle.CACHE_ALIAS].get(_account_key(username), 0)
    return failures >= ACCOUNT_LIMIT


def record_failure(request: HttpRequest, username: str) -> None:
    login_throttle.record_failure(request, username, ip=caller_ip(request))
    login_throttle.count(_account_key(username))


def reset(request: HttpRequest, username: str) -> None:
    login_throttle.reset(request, username, ip=caller_ip(request))
