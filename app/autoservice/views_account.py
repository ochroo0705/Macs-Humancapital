"""The desktop's Файл tab on the web (account.py). All need a token.

POST me/password        {old, new, confirm}  Нууц үг солих, for the signed-in user (any user, ChngPass.pas)
POST me/unlock          {password}           opens the program lock (any user, car_main.pas:1083)
GET  users                                   Хэрэглэгчийн эрх: every user but SYSDBA (g / j / all)
PUT  users/<user_name>  {role, aggregate, body, teller}  rewrite RGHT_SERV (g / all)

Wrong passwords on both POST routes count towards the sign-in lock (throttle.py), so they cannot be used to guess.
"""

from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from autoservice import account, throttle, tokens
from autoservice.views import _body, allowed, any_user, error, forbidden, ok, token_required

NO_USERS = "Та хэрэглэгчийн эрхийг тохируулах эрхгүй"  # UserList.pas:83


def _user(request: HttpRequest) -> str:
    u: tokens.TokenUser = request.autoservice_user  # type: ignore[attr-defined]
    return u.username


@csrf_exempt
@require_POST
@token_required
@any_user
def change_password(request: HttpRequest) -> JsonResponse:
    body = _body(request)
    name = _user(request)
    old, new, confirm = (str(body.get(k) or "") for k in ("old", "new", "confirm"))
    try:
        new = account.check_new_password(old, new, confirm)
    except account.AccountError as e:
        return error(400, str(e))
    if throttle.is_locked(request, name):
        return error(429, throttle.LOCK_MESSAGE)
    if not account.password_ok(name, old):
        throttle.record_failure(request, name)
        return error(400, account.OLD_WRONG)
    with transaction.atomic():
        account.set_password(name, new)
    return ok({"message": account.CHANGED})


@csrf_exempt
@require_POST
@token_required
@any_user
def unlock(request: HttpRequest) -> HttpResponse:
    name = _user(request)
    if throttle.is_locked(request, name):
        return error(429, throttle.LOCK_MESSAGE)
    if not account.password_ok(name, str(_body(request).get("password") or "")):
        throttle.record_failure(request, name)
        # 400, not 401: the web app reads a 401 as "the session ended" and signs the user out
        return error(400, account.LOCK_WRONG)
    return HttpResponse(status=204)


@require_GET
@token_required
def user_list(request: HttpRequest) -> JsonResponse:
    if not allowed(request, lambda p: p["users"]["view"]):
        return error(403, NO_USERS)
    return ok({"results": account.users()})


@csrf_exempt
@require_http_methods(["PUT"])
@token_required
def user_item(request: HttpRequest, user_name: str) -> HttpResponse:
    if not allowed(request, lambda p: p["users"]["edit"]):
        return forbidden()
    try:
        serv = account.build(_body(request))
        with transaction.atomic():
            found = account.set_rights(user_name, serv)
    except account.AccountError as e:
        return error(400, str(e))
    if not found:
        return error(404, "Хэрэглэгч олдсонгүй.")
    return ok({"user_name": user_name, "rights_serv": serv, **account.describe(serv)})
