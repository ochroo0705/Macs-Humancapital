"""Online Auto Service JSON API (mounted at /api/autoservice/).

Token based: no cookie, no session, no Django login. `login` trades a MACS user name and password for a bearer
token; every other route needs `Authorization: Bearer <token>`. Runs in the same process as the Human Capital app.
"""

import json
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from functools import wraps
from typing import Any

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from autoservice import account, line_checks, passwords, rights, throttle, tokens
from autoservice.registry import DEFAULT_LIMIT, DIRECTORIES, MAX_LIMIT, Directory

View = Callable[..., HttpResponse]


def error(status: int, message: str) -> JsonResponse:
    return JsonResponse({"error": {"message": message}}, status=status, json_dumps_params={"ensure_ascii": False})


def ok(data: Any, status: int = 200) -> JsonResponse:
    return JsonResponse(data, status=status, safe=not isinstance(data, list), json_dumps_params={"ensure_ascii": False})


def clean(value: Any) -> Any:
    """A column value as JSON: Firebird CHAR padding stripped, numbers and dates in plain JSON types."""
    if isinstance(value, str):
        return value.rstrip()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bytes | memoryview):
        return None  # blobs (pictures) are not part of the lists
    return value


def bearer(request: HttpRequest) -> tokens.TokenUser | None:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return tokens.read(token.strip())


FORBIDDEN = "Танд энэ үйлдлийн эрх байхгүй."
NO_APP = "Та автосервисийн программыг ашиглах эрхгүй байна!"  # car_main.pas:1325


def enforced() -> bool:
    """Does the API refuse what the user's desktop rights do not allow (rights.py)? settings.AUTOSERVICE_ENFORCE_RIGHTS,
    default True; turning it off only reports the rights, as before."""
    return bool(getattr(settings, "AUTOSERVICE_ENFORCE_RIGHTS", True))


def rights_of(request: HttpRequest) -> str:
    """The signed-in user's effective rights (rights.effective). A token issued before it carried RGHT_SERV has the
    row read once per request."""
    cached = getattr(request, "_autoservice_rights", None)
    if cached is not None:
        return str(cached)
    u: tokens.TokenUser = request.autoservice_user  # type: ignore[attr-defined]
    serv = u.rights_serv
    if serv is None:
        found = _find_login(u.username)
        serv = found[5] if found else ""
    value = rights.effective(u.username, serv)
    request._autoservice_rights = value  # type: ignore[attr-defined]
    return value


def allowed(request: HttpRequest, check: Callable[[dict[str, Any]], bool]) -> bool:
    """Does `check` pass on the user's permissions (rights.permissions)? Always, when rights are not enforced."""
    return not enforced() or check(rights.permissions(rights_of(request)))


def forbidden() -> JsonResponse:
    return error(403, FORBIDDEN)


def writes_need(check: Callable[[dict[str, Any], str], bool]) -> Callable[[View], View]:
    """Refuse (403) a route's writes (any method but GET / HEAD) unless `check(permissions, method)` passes. Goes
    below @token_required."""

    def decorate(view: View) -> View:
        @wraps(view)
        def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            method = request.method or "GET"
            if method not in ("GET", "HEAD") and not allowed(request, lambda p: check(p, method)):
                return forbidden()
            return view(request, *args, **kwargs)

        return wrapper

    return decorate


def any_user(view: View) -> View:
    """Mark a route a signed-in user may call without any of the program's rights (me, logout)."""
    view._autoservice_any_user = True  # type: ignore[attr-defined]
    return view


def token_required(view: View) -> View:
    open_to_all = getattr(view, "_autoservice_any_user", False)

    @wraps(view)
    def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        user = bearer(request)
        if user is None:
            response = error(401, "Нэвтрэх шаардлагатай эсвэл хугацаа дууссан.")
            response["WWW-Authenticate"] = "Bearer"
            return response
        request.autoservice_user = user  # type: ignore[attr-defined]
        if not open_to_all and not allowed(request, lambda p: p["use_app"]):
            return error(403, NO_APP)
        return view(request, *args, **kwargs)

    return wrapper


def _body(request: HttpRequest) -> dict[str, Any]:
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _find_login(username: str) -> tuple[str, str, str, int | None, str, str] | None:
    """(user name, password, rights, branch id, email, service rights) of the SECURITY row for this name,
    case-insensitive. Service rights is RGHT_SERV, the desktop AutoService program's rights (see rights.py)."""
    with connection.cursor() as c:
        c.execute(
            "SELECT USER_NAME, PASSW, RGHT, BRANCH_IDENT, EMAIL, RGHT_SERV FROM SECURITY "
            "WHERE UPPER(USER_NAME) = UPPER(%s)",
            [username],
        )
        row = c.fetchone()
    if row is None:
        return None
    name, passw, rights_, branch, email, serv = row
    return (
        str(name).strip(),
        str(passw or ""),
        str(rights_ or "").strip(),
        branch,
        str(email or "").strip(),
        str(serv or "").strip(),
    )


def _service_rights(username: str, rights_serv: str | None) -> dict[str, Any]:
    """The `rights_serv` string the desktop would use for this user and what it allows (rights.permissions)."""
    serv = rights.effective(username, rights_serv)
    return {"rights_serv": serv, "permissions": rights.permissions(serv)}


@csrf_exempt
@require_POST
def login(request: HttpRequest) -> JsonResponse:
    body = _body(request)
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    if not username or not password:
        return error(400, "Нэвтрэх нэр, нууц үгээ оруулна уу.")
    if throttle.is_locked(request, username):
        return error(429, throttle.LOCK_MESSAGE)
    found = _find_login(username)
    # One answer for an unknown name and a wrong password, so the API does not reveal which names exist.
    if found is None or not passwords.matches(found[1], password):
        throttle.record_failure(request, username)
        return error(401, "Нэвтрэх нэр эсвэл нууц үг буруу байна.")
    name, _, rights_, branch, email, serv = found
    throttle.reset(request, username)
    service = _service_rights(name, serv)
    if enforced() and not service["permissions"]["use_app"]:  # the desktop disconnects such a user (car_main.pas:1315)
        return error(403, NO_APP)
    token, expires_at = tokens.issue(name, rights_, service["rights_serv"])
    return ok(
        {
            "accessToken": token,
            "tokenType": "Bearer",
            "expiresAt": expires_at,
            "user": {"username": name, "rights": rights_, "email": email, "branch_id": branch, **service},
        }
    )


@csrf_exempt
@require_POST
@token_required
@any_user
def logout(request: HttpRequest) -> HttpResponse:
    # Tokens are stateless and cannot be revoked; the client drops its copy. They expire on their own.
    return HttpResponse(status=204)


@require_GET
@token_required
@any_user
def me(request: HttpRequest) -> JsonResponse:
    u: tokens.TokenUser = request.autoservice_user  # type: ignore[attr-defined]
    serv = u.rights_serv
    if serv is None:  # a token issued before it carried RGHT_SERV: read the row (the user may since have gone)
        found = _find_login(u.username)
        serv = found[5] if found else ""
    service = _service_rights(u.username, serv)
    lines = _line_rights(u.username)
    return ok(
        {
            "username": u.username,
            "rights": u.rights,
            "expiresAt": u.expires_at,
            **service,
            "lines": lines,
            # idle seconds before the program locks itself (account.lock_seconds, car_main.pas:1377)
            "lock_seconds": account.lock_seconds(),
        }
    )


def _line_rights(username: str) -> dict[str, bool] | None:
    """May this user enter parts on a card, change a line's price, change one line's discount (line_checks.py).
    None when the options cannot be read: /me must keep answering, the web app checks the session with it."""
    try:
        opts = line_checks.load_options()
    except DatabaseError:
        return None
    return {
        "parts": opts.register_sales,
        "price": line_checks.may_edit_price(opts, username),
        "discount": line_checks.may_edit_discount(opts, username),
    }


@require_GET
@token_required
def directory_index(request: HttpRequest) -> JsonResponse:
    return ok({"directories": sorted(DIRECTORIES)})


def _int(value: str | None, default: int, low: int, high: int) -> int:
    try:
        return min(max(int(value or default), low), high)
    except ValueError:
        return default


def _select(d: Directory, where: str, params: list[Any], limit: int, offset: int) -> tuple[list[dict[str, Any]], int]:
    cols = ", ".join(d.columns.values())
    keys = list(d.columns)
    with connection.cursor() as c:
        c.execute(f"SELECT COUNT(*) FROM {d.table}{where}", params)  # noqa: S608 - names are constants (registry.py)
        total = int(c.fetchone()[0])
        c.execute(
            f"SELECT FIRST {int(limit)} SKIP {int(offset)} {cols} FROM {d.table}{where} ORDER BY {d.order}",  # noqa: S608
            params,
        )
        rows = [dict(zip(keys, (clean(v) for v in row), strict=True)) for row in c.fetchall()]
    return rows, total


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def directory(request: HttpRequest, slug: str) -> HttpResponse:
    d = DIRECTORIES.get(slug)
    if d is None:
        return error(404, "Ийм лавлах байхгүй.")
    if request.method == "POST":
        from autoservice import views_dirs  # noqa: PLC0415 - views_dirs imports this module

        return views_dirs.create(request, slug)
    limit = _int(request.GET.get("limit"), DEFAULT_LIMIT, 1, MAX_LIMIT)
    offset = _int(request.GET.get("offset"), 0, 0, 10_000_000)
    conditions: list[str] = [f"({d.where})"] if d.where else []
    params: list[Any] = []
    q = request.GET.get("q", "").strip()
    if q and d.search:
        # CAST: otherwise Firebird sizes the parameter to the column, and "%q%" longer than a CHAR(8) fails.
        like = " OR ".join(f"UPPER({col}) LIKE UPPER(CAST(%s AS VARCHAR(255)))" for col in d.search)
        conditions.append(f"({like})")
        params = [f"%{q}%"] * len(d.search)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    rows, total = _select(d, where, params, limit, offset)
    return ok({"count": total, "limit": limit, "offset": offset, "results": rows})
