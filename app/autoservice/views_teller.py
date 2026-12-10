"""Teller module routes (all need a token):

GET teller/codes                                  every user's teller code (Teller_cod.pas)
PUT teller/codes/<user_name>                      {code} set one user's code (teller manager only, Teller_cod.pas:65)
GET teller/refs                                   the windows' lookups (teller_catalog.refs)
GET teller/items[?class=]                         parts to choose from
GET teller/items/<id>                             a part's information and stock (Сэлбэг хайх)
GET/POST teller/items/<id>/oem, PUT/DELETE teller/oem/<id>                 OEM codes
GET/POST teller/items/<id>/catalog                the models a part fits; POST is "Нэмэх" (Каталог оруулах)
POST teller/sync {source, dest}                   Дүйцүүлэх (SYNCRONIZE_PARTS)
GET/POST teller/models, PUT/DELETE teller/models/<id>                      car models (Модель)
GET/POST teller/models/<id>/parts, PUT/DELETE teller/model-parts/<id>      the parts that fit a model
GET teller/search?mode=model|oem&...              Сэлбэг хайх
GET/POST teller/talons, GET/PUT/DELETE teller/talons/<id>                  talons
POST teller/talons/<id>/lines {item_id}, PUT/DELETE teller/talons/<id>/lines/<line> {quantity}
GET/POST teller/quests, GET/PUT/DELETE teller/quests/<id>                  quests (Асуулга)
GET teller/asked?from&to                          Асуусан сэлбэг
GET teller/report?teller&from&to                  Тайлан
"""

from collections.abc import Callable
from typing import Any

from django.db import DatabaseError, transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from autoservice import teller, teller_catalog, teller_docs, tokens
from autoservice.teller_catalog import NotFound, TellerError
from autoservice.views import _body, allowed, error, forbidden, ok, token_required

# Teller_cod.pas:53-58, shown when the window is opened without g / tm / j / all.
NO_CODES = "Та теллерийн мэдээллийг өөрчлөх эрхгүй"
# The desktop's messages when a window is opened, or a row changed, without the right.
NO_MODEL = "Та Модель -> Сэлбэг оруулах цонхыг ашиглах эрхгүй!"
NO_CATALOG = "Та сэлбэгийн каталог засах эрхгүй!"
NO_SEARCH = "Та сэлбэгийн каталог харах эрхгүй!"
NO_QUEST = "Та сэлбэгийн асуулга харах эрхгүй!"
NO_REPORT = "Та энэ тайланг харах эрхгүй!"
NO_INSERT = "Та шинээр гүйлгээ хийх эрхгүй!"
NO_EDIT = "Та гүйлгээ засах эрхгүй!"
NO_DELETE = "Та гүйлгээ устгах эрхгүй!"
NO_SYNC = "Та шинээр мэдээлэл оруулах эрхгүй!"
NOT_FOUND = "Бичлэг олдсонгүй."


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


def _w(key: str) -> Callable[[dict[str, Any]], bool]:
    return lambda p: bool(p["teller_windows"][key])


def _user(request: HttpRequest) -> str:
    u: tokens.TokenUser = request.autoservice_user  # type: ignore[attr-defined]
    return u.username


def _manager(request: HttpRequest) -> bool:
    """tm sees every user's talons and quests; others their own."""
    return allowed(request, _w("manager"))


def _run(fn: Callable[[], Any], status: int = 200) -> HttpResponse:
    """Run a change in one transaction; a teller error is a 400 with its message, a missing row a 404."""
    try:
        with transaction.atomic():
            result = fn()
    except TellerError as e:
        return error(400, str(e))
    except NotFound:
        return error(404, NOT_FOUND)
    except DatabaseError as e:
        lines = [x for x in str(e).splitlines() if x.strip()]
        return error(400, f"Хадгалж чадсангүй: {lines[-1] if lines else e.__class__.__name__}")
    if result is None:
        return HttpResponse(status=204)
    return ok(result, status=status)


def _guard(request: HttpRequest, view_key: str, view_msg: str, edit_key: str, edit_msg: str) -> HttpResponse | None:
    """The window's right for every method, and its edit right for a change."""
    if not allowed(request, _w(view_key)):
        return error(403, view_msg)
    if request.method not in ("GET", "HEAD") and not allowed(request, _w(edit_key)):
        return error(403, edit_msg)
    return None


def _query(fn: Callable[[], Any]) -> HttpResponse:
    try:
        return ok(fn())
    except TellerError as e:
        return error(400, str(e))
    except NotFound:
        return error(404, NOT_FOUND)


@require_GET
@token_required
def refs(request: HttpRequest) -> HttpResponse:
    if not allowed(request, lambda p: p["teller"]):
        return forbidden()
    return ok(teller_catalog.refs())


@require_GET
@token_required
def item_list(request: HttpRequest) -> HttpResponse:
    if not allowed(request, lambda p: p["teller"]):
        return forbidden()
    return _query(lambda: {"results": teller_catalog.items(teller_catalog.ref_id(request.GET.get("class"), "Ангилал"))})


@require_GET
@token_required
def item_detail(request: HttpRequest, pk: int) -> HttpResponse:
    if not allowed(request, _w("search")):
        return error(403, NO_SEARCH)
    return _query(lambda: teller_catalog.part_info(pk))


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def item_oem(request: HttpRequest, pk: int) -> HttpResponse:
    if refused := _guard(request, "catalog", NO_CATALOG, "catalog_edit", "Та сэлбэгийн каталог нэмэх эрхгүй!"):
        return refused
    if request.method == "GET":
        return ok({"results": teller_catalog.oem_codes(pk)})
    body = _body(request)
    return _run(lambda: teller_catalog.add_oem(pk, teller_catalog.parse_oem(body)), 201)


@csrf_exempt
@require_http_methods(["PUT", "DELETE"])
@token_required
def oem_item(request: HttpRequest, pk: int) -> HttpResponse:
    msg = "Та сэлбэгийн каталог засах эрхгүй!" if request.method == "PUT" else "Та сэлбэгийн каталог устгах эрхгүй!"
    if refused := _guard(request, "catalog", NO_CATALOG, "catalog_edit", msg):
        return refused
    if request.method == "DELETE":
        return _run(lambda: teller_catalog.delete_oem(pk))
    body = _body(request)
    return _run(lambda: teller_catalog.update_oem(pk, teller_catalog.parse_oem(body)))


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def item_catalog(request: HttpRequest, pk: int) -> HttpResponse:
    if refused := _guard(request, "catalog", NO_CATALOG, "catalog_edit", NO_INSERT):
        return refused
    if request.method == "GET":
        return ok({"results": teller_catalog.catalog(pk)})
    body = _body(request)
    return _run(lambda: teller_catalog.add_to_catalog(pk, body), 201)


@csrf_exempt
@require_http_methods(["POST"])
@token_required
def sync(request: HttpRequest) -> HttpResponse:
    if not allowed(request, _w("catalog")):
        return error(403, NO_CATALOG)
    if not allowed(request, _w("sync")):
        return error(403, NO_SYNC)
    body = _body(request)
    return _run(lambda: teller_catalog.synchronize(body.get("source"), body.get("dest")))


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def model_list(request: HttpRequest) -> HttpResponse:
    if refused := _guard(request, "catalog", NO_MODEL, "catalog_edit", NO_INSERT):
        return refused
    if request.method == "GET":
        return ok({"results": teller_catalog.models()})
    body = _body(request)
    return _run(lambda: teller_catalog.create_model(teller_catalog.parse_model(body)), 201)


@csrf_exempt
@require_http_methods(["PUT", "DELETE"])
@token_required
def model_item(request: HttpRequest, pk: int) -> HttpResponse:
    msg = NO_EDIT if request.method == "PUT" else "Та модель сэлбэгийн мэдээлэл устгах эрхгүй!"
    if refused := _guard(request, "catalog", NO_MODEL, "catalog_edit", msg):
        return refused
    if request.method == "DELETE":
        return _run(lambda: teller_catalog.delete_model(pk))
    body = _body(request)
    return _run(lambda: teller_catalog.update_model(pk, teller_catalog.parse_model(body)))


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def model_parts(request: HttpRequest, pk: int) -> HttpResponse:
    if refused := _guard(request, "catalog", NO_MODEL, "catalog_edit", NO_INSERT):
        return refused
    if request.method == "GET":
        return ok({"results": teller_catalog.model_parts(pk)})
    body = _body(request)
    return _run(lambda: teller_catalog.add_model_part(pk, body), 201)


@csrf_exempt
@require_http_methods(["PUT", "DELETE"])
@token_required
def model_part_item(request: HttpRequest, pk: int) -> HttpResponse:
    msg = NO_EDIT if request.method == "PUT" else "Та модель сэлбэгийн мэдээлэл устгах эрхгүй!"
    if refused := _guard(request, "catalog", NO_CATALOG, "catalog_edit", msg):
        return refused
    if request.method == "DELETE":
        return _run(lambda: teller_catalog.delete_part(pk))
    body = _body(request)
    return _run(lambda: teller_catalog.update_part_note(pk, body))


@require_GET
@token_required
def search(request: HttpRequest) -> HttpResponse:
    if not allowed(request, _w("search")):
        return error(403, NO_SEARCH)
    return _query(lambda: teller_catalog.search(request.GET.dict()))


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def talon_list(request: HttpRequest) -> HttpResponse:
    if refused := _guard(request, "search", NO_SEARCH, "docs_edit", NO_INSERT):
        return refused
    user, mgr = _user(request), _manager(request)
    if request.method == "GET":
        return ok({"results": teller_docs.talons(user, mgr)})
    body = _body(request)

    def create() -> dict[str, Any]:
        pk = teller_docs.create_talon(teller_docs.parse_talon(body), user, teller_docs.teller_code(user))
        return teller_docs.talon(pk, user, True)

    return _run(create, 201)


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
@token_required
def talon_item(request: HttpRequest, pk: int) -> HttpResponse:
    msg = NO_DELETE if request.method == "DELETE" else NO_EDIT
    if refused := _guard(request, "search", NO_SEARCH, "docs_edit", msg):
        return refused
    user, mgr = _user(request), _manager(request)
    if request.method == "GET":
        return _query(lambda: teller_docs.talon(pk, user, mgr))
    if request.method == "DELETE":
        return _run(lambda: teller_docs.delete_talon(pk, user, mgr))
    body = _body(request)

    def update() -> dict[str, Any]:
        teller_docs.update_talon(pk, teller_docs.parse_talon(body), user, mgr)
        return teller_docs.talon(pk, user, mgr)

    return _run(update)


@csrf_exempt
@require_http_methods(["POST"])
@token_required
def talon_lines(request: HttpRequest, pk: int) -> HttpResponse:
    if refused := _guard(request, "search", NO_SEARCH, "docs_edit", NO_INSERT):
        return refused
    user, mgr = _user(request), _manager(request)
    body = _body(request)

    def add() -> dict[str, Any]:
        teller_docs.add_talon_part(pk, body.get("item_id"), user, mgr)
        return teller_docs.talon(pk, user, mgr)

    return _run(add, 201)


@csrf_exempt
@require_http_methods(["PUT", "DELETE"])
@token_required
def talon_line(request: HttpRequest, pk: int, line: int) -> HttpResponse:
    msg = NO_DELETE if request.method == "DELETE" else NO_EDIT
    if refused := _guard(request, "search", NO_SEARCH, "docs_edit", msg):
        return refused
    user, mgr = _user(request), _manager(request)
    body = _body(request)

    def change() -> dict[str, Any]:
        if request.method == "DELETE":
            teller_docs.delete_talon_line(pk, line, user, mgr)
        else:
            teller_docs.set_talon_quantity(pk, line, body.get("quantity"), user, mgr)
        return teller_docs.talon(pk, user, mgr)

    return _run(change)


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def quest_list(request: HttpRequest) -> HttpResponse:
    if refused := _guard(request, "search", NO_QUEST, "docs_edit", "Та гүйлгээ нэмэх эрхгүй!"):
        return refused
    user, mgr = _user(request), _manager(request)
    if request.method == "GET":
        return ok({"results": teller_docs.quests(user, mgr)})
    body = _body(request)

    def create() -> dict[str, Any]:
        pk = teller_docs.create_quest(teller_docs.parse_quest(body), user, teller_docs.teller_code(user))
        return teller_docs.quest(pk, user, True)

    return _run(create, 201)


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
@token_required
def quest_item(request: HttpRequest, pk: int) -> HttpResponse:
    msg = NO_DELETE if request.method == "DELETE" else NO_EDIT
    if refused := _guard(request, "search", NO_QUEST, "docs_edit", msg):
        return refused
    user, mgr = _user(request), _manager(request)
    if request.method == "GET":
        try:
            return ok(teller_docs.quest(pk, user, mgr))
        except NotFound:
            return error(404, "Таны хайсан асуулга олдсонгүй")
    if request.method == "DELETE":
        return _run(lambda: teller_docs.delete_quest(pk, user, mgr))
    body = _body(request)

    def update() -> dict[str, Any]:
        teller_docs.update_quest(pk, teller_docs.parse_quest(body), user, mgr)
        return teller_docs.quest(pk, user, mgr)

    return _run(update)


@require_GET
@token_required
def asked(request: HttpRequest) -> HttpResponse:
    if not allowed(request, _w("asked")):
        return error(403, NO_REPORT)
    return _query(lambda: {"results": teller_docs.asked(request.GET.dict(), _user(request), _manager(request))})


@require_GET
@token_required
def report(request: HttpRequest) -> HttpResponse:
    if not allowed(request, _w("search")):
        return error(403, NO_REPORT)
    return _query(lambda: {"results": teller_docs.report(request.GET.dict())})
