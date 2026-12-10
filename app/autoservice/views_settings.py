"""Settings routes (under /api/autoservice/, all need a token):

  GET   settings                    the main settings (company, accounts, VAT, payment methods, Бусад)
  PUT   settings                    «Хадгалах»: the INFO columns sent (settings_edit.py)
  GET   settings/accounts?kind=     the account pickers: income | settlement | expense | all
  GET   settings/items              «Ажил <-> Бараа»: the ITEMs of type 10
  GET   settings/pictures/<1|2>     INFO.PIC1 / PIC2 as the image file; PUT {data: base64 | null}
  POST  settings/advanced/unlock    {password}: the signed-in user's own password -> a 10-minute `advancedToken`
  GET   settings/advanced           the Advanced tab; needs the token in the `X-Advanced-Token` header; PUT saves it

The Advanced part is never part of `settings`: the password check happens here, on the server, so a screen that merely
hides the tab would not be enough to read it.
"""

from collections.abc import Callable
from typing import Any

from django.db import DatabaseError, transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from autoservice import passwords, program_settings, settings_edit, throttle, tokens
from autoservice.views import _body, _find_login, allowed, error, forbidden, ok, token_required

ADVANCED_HEADER = "X-Advanced-Token"
LOCKED = "Advanced тохиргоог нээхийн тулд нууц үгээ оруулна уу."
# car_cfg.pas EnterConfig
NO_WINDOW = "Та автосервисийн тохиргоог засах эрхгүй!"


def _username(request: HttpRequest) -> str:
    u: tokens.TokenUser = request.autoservice_user  # type: ignore[attr-defined]
    return u.username


def _save(request: HttpRequest, fn: Callable[[dict[str, Any]], Any]) -> HttpResponse | None:
    """Runs a save in a transaction; None when it went through, else the error answer."""
    if not allowed(request, lambda p: p["settings_edit"]):
        return error(403, NO_WINDOW)
    try:
        with transaction.atomic():
            fn(_body(request))
    except settings_edit.SettingsError as e:
        return error(400, str(e))
    except DatabaseError as e:
        lines = [x for x in str(e).splitlines() if x.strip()]
        return error(400, f"Хадгалж чадсангүй: {lines[-1] if lines else e.__class__.__name__}")
    return None


@csrf_exempt
@require_http_methods(["GET", "PUT"])
@token_required
def settings_main(request: HttpRequest) -> HttpResponse:
    if request.method == "PUT":
        refused = _save(request, lambda b: settings_edit.save_main(settings_edit.parse_main(b)))
        if refused:
            return refused
    return ok(program_settings.main())


@require_GET
@token_required
def settings_accounts(request: HttpRequest) -> HttpResponse:
    try:
        return ok({"results": settings_edit.accounts(request.GET.get("kind", "all"))})
    except settings_edit.SettingsError as e:
        return error(400, str(e))


@require_GET
@token_required
def settings_items(request: HttpRequest) -> HttpResponse:
    return ok({"results": settings_edit.item_choices()})


@csrf_exempt
@require_http_methods(["GET", "PUT"])
@token_required
def settings_picture(request: HttpRequest, n: int) -> HttpResponse:
    if n not in settings_edit.PICTURE_COLUMN:
        return error(404, "Зураг олдсонгүй.")
    if request.method == "PUT":
        refused = _save(request, lambda b: settings_edit.save_picture(n, settings_edit.parse_picture(b)))
        return refused or HttpResponse(status=204)
    data = settings_edit.picture(n)
    if not data:
        return error(404, "Зураг оруулаагүй байна.")
    response = HttpResponse(data, content_type=settings_edit.picture_type(data) or "application/octet-stream")
    response["Cache-Control"] = "no-store"
    return response


# UserAcc.pas EnterUserAcc
NO_USER_ACCOUNTS = "Та няравын дансыг засах эрхгүй"


@csrf_exempt
@require_http_methods(["PUT"])
@token_required
def user_accounts(request: HttpRequest, username: str) -> HttpResponse:
    """PUT user-accounts/<user>: the accounts the user posts to (SECURITY AGGREG_* / KUZOV_* / AGR_*)."""
    if not allowed(request, lambda p: p["user_accounts_write"]):
        return error(403, NO_USER_ACCOUNTS)
    try:
        with transaction.atomic():
            found = settings_edit.save_user_accounts(username, settings_edit.parse_user_accounts(_body(request)))
    except settings_edit.SettingsError as e:
        return error(400, str(e))
    return HttpResponse(status=204) if found else error(404, "Хэрэглэгч олдсонгүй.")


@csrf_exempt
@require_POST
@token_required
def advanced_unlock(request: HttpRequest) -> JsonResponse:
    if not allowed(request, lambda p: p["settings_advanced"]):  # the configuration window (car_cfg.pas:272)
        return forbidden()
    username = _username(request)
    password = str(_body(request).get("password") or "")
    if not password:
        return error(400, "Нууц үгээ оруулна уу.")
    # Counted apart from the sign-in: guessing the Advanced password must not lock the user out of signing in.
    key = f"advanced:{username}"
    if throttle.is_locked(request, key):
        return error(429, throttle.LOCK_MESSAGE)
    found = _find_login(username)
    if found is None or not passwords.matches(found[1], password):
        throttle.record_failure(request, key)
        # 403, not 401: a 401 means "the session ended" to the web app and its proxy, and would sign the user out.
        return error(403, "Нууц үг буруу байна.")
    throttle.reset(request, key)
    token, expires_at = tokens.issue_advanced(username)
    return ok({"advancedToken": token, "expiresAt": expires_at})


@csrf_exempt
@require_http_methods(["GET", "PUT"])
@token_required
def settings_advanced(request: HttpRequest) -> HttpResponse:
    if not allowed(request, lambda p: p["settings_advanced"]):
        return forbidden()
    if not tokens.read_advanced(request.headers.get(ADVANCED_HEADER, ""), _username(request)):
        return error(403, LOCKED)
    if request.method == "PUT":
        refused = _save(request, lambda b: settings_edit.save_advanced(settings_edit.parse_advanced(b)))
        if refused:
            return refused
    return ok(program_settings.advanced())
