"""Slow down password guessing: failed logins are counted per IP+username and per IP, in a shared cache.

Two limits inside one fixed window: USER_LIMIT failures for the same username from the same IP, and IP_LIMIT
failures from one IP over all usernames (someone trying many accounts). While a limit is reached the login
backend refuses every attempt, even with the right password. A good login clears the IP+username counter.
Every function takes an optional `ip`: a caller that knows the visitor's IP better than this request does (the
auto-service API behind its web app's server, see autoservice/throttle.py) passes it; None = from the request.
The counters live in the file cache "throttle", so all workers on the server share them and a restart keeps them.
"""

import hashlib

from django.core.cache import caches
from django.http import HttpRequest

CACHE_ALIAS = "throttle"
USER_LIMIT = 5
IP_LIMIT = 20
WINDOW_SECONDS = 15 * 60
LOCK_MESSAGE = "Нэвтрэх оролдлого хэт олон удаа буруу боллоо. 15 минутын дараа дахин оролдоно уу."


def _ip(request: HttpRequest | None, ip: str | None = None) -> str:
    if ip:
        return ip
    from accounts.middleware import client_ip  # late: middleware imports models

    return (client_ip(request) if request is not None else None) or "unknown"


def _key(*parts: str) -> str:
    return "login-throttle:" + hashlib.sha256("|".join(parts).encode()).hexdigest()


def _user_key(request: HttpRequest | None, username: str, ip: str | None = None) -> str:
    return _key("user", _ip(request, ip), username.strip().lower()[:150])


def _ip_key(request: HttpRequest | None, ip: str | None = None) -> str:
    return _key("ip", _ip(request, ip))


def is_locked(request: HttpRequest | None, username: str, ip: str | None = None) -> bool:
    cache = caches[CACHE_ALIAS]
    user_failures: int = cache.get(_user_key(request, username, ip), 0)
    ip_failures: int = cache.get(_ip_key(request, ip), 0)
    return user_failures >= USER_LIMIT or ip_failures >= IP_LIMIT


def count(key: str) -> None:
    """Add one failure to `key` in the current window (a new window starts when there is none)."""
    cache = caches[CACHE_ALIAS]
    if cache.add(key, 1, timeout=WINDOW_SECONDS):
        return
    try:
        cache.incr(key)
    except ValueError:  # the window ended between add and incr: start a new one
        cache.set(key, 1, timeout=WINDOW_SECONDS)


def record_failure(request: HttpRequest | None, username: str, ip: str | None = None) -> None:
    count(_user_key(request, username, ip))
    count(_ip_key(request, ip))


def reset(request: HttpRequest | None, username: str, ip: str | None = None) -> None:
    caches[CACHE_ALIAS].delete(_user_key(request, username, ip))
