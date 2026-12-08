"""Teller module routes (all need a token):

GET teller/codes                 every user's teller code (Teller_cod.pas)
PUT teller/codes/<user_name>     {code} set one user's code (teller manager only, Teller_cod.pas:65)
"""

from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from autoservice import teller
from autoservice.views import _body, allowed, error, forbidden, ok, token_required

# Teller_cod.pas:53-58, shown when the window is opened without g / tm / j / all.
NO_CODES = "Та теллерийн мэдээллийг өөрчлөх эрхгүй"


@require_GET
@token_required
def code_list(request: HttpRequest) -> JsonResponse:
    if not allowed(request, lambda p: p["teller_codes"]["view"]):
        return error(403, NO_CODES)
    return ok({"results": teller.codes()})


@csrf_exempt
@require_http_methods(["PUT"])
@token_required
def code_item(request: HttpRequest, user_name: str) -> HttpResponse:
    if not allowed(request, lambda p: p["teller_codes"]["view"] and p["teller_codes"]["edit"]):
        return forbidden()
    data = _body(request)
    if "code" not in data:
        return error(400, "Теллерийн код (code) өгөөгүй байна.")
    try:
        code = teller.clean_code(data["code"])
    except teller.TellerError as e:
        return error(400, str(e))
    with transaction.atomic():
        found = teller.set_code(user_name, code)
    return ok({"user_name": user_name, "code": code or ""}) if found else error(404, "Хэрэглэгч олдсонгүй.")
