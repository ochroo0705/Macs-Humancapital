"""Editing the directories (all need a token; the rules are in dir_edit.py and dir_more.py):

POST           dirs/<slug>        add a row (GET lists them: views.directory)
GET/PUT/DELETE dirs/<slug>/<id>   one row / change the fields sent / delete
GET/POST       mechanics          Засварчид, инженерүүд: the two grids / move employees between them
GET/POST/PUT/DELETE car-templates Хүлээлцэх эд ангиуд of a car type

A directory that is not editable answers 405 to the writes (its GET stays as it is).
"""

import json
from typing import Any

from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from autoservice import dir_edit, dir_more
from autoservice.registry import DIRECTORIES
from autoservice.views import allowed, error, forbidden, ok, token_required

NOT_FOUND = "Бичлэг олдсонгүй."
READ_ONLY = "Энэ лавлахыг засах боломжгүй."
# emp_autoservice.pas EnterAutosrvEmps (sic: the desktop names the car owners here)
NO_MECHANICS = "Та автомашин эзэмшигчдийн мэдээлэл засах эрхгүй!"


def _json(request: HttpRequest) -> dict[str, Any] | None:
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _row(slug: str, pk: int, status: int = 200) -> JsonResponse:
    row = dir_edit.load(slug, pk)
    return error(404, NOT_FOUND) if row is None else ok(row, status)


def _may_write(request: HttpRequest, slug: str) -> bool:
    """Customers: NEWCUST.pas's codes; works and work types: WS_works.pas's (all only); the car directories:
    car_ref.pas's (rights.permissions)."""
    key = {"customers": "customers_write", "works": "works_write", "work-types": "works_write"}.get(slug, "dirs_write")
    return allowed(request, lambda p: p[key])


def _save(request: HttpRequest, slug: str, pk: int | None) -> HttpResponse:
    if dir_edit.editable(slug) is None:
        return error(405, READ_ONLY)
    if not _may_write(request, slug):
        return forbidden()
    body = _json(request)
    if body is None:
        return error(400, "JSON биш хүсэлт байна.")
    try:
        data = dir_edit.parse(slug, body, partial=pk is not None)
        with transaction.atomic():
            if pk is None:
                pk = dir_edit.create(slug, data)
                status = 201
            elif dir_edit.update(slug, pk, data):
                status = 200
            else:
                return error(404, NOT_FOUND)
    except dir_edit.DirError as e:
        return error(400, str(e))
    return _row(slug, pk, status)


def create(request: HttpRequest, slug: str) -> HttpResponse:
    """POST dirs/<slug>, from views.directory (which has checked the token)."""
    return _save(request, slug, None)


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
@token_required
def directory_item(request: HttpRequest, slug: str, pk: int) -> HttpResponse:
    if slug not in DIRECTORIES:
        return error(404, "Ийм лавлах байхгүй.")
    if request.method == "PUT":
        return _save(request, slug, pk)
    if request.method == "DELETE":
        if dir_edit.editable(slug) is None:
            return error(405, READ_ONLY)
        if not _may_write(request, slug):
            return forbidden()
        try:
            with transaction.atomic():
                deleted = dir_edit.delete(slug, pk)
        except dir_edit.DirError as e:
            return error(409, str(e))
        return HttpResponse(status=204) if deleted else error(404, NOT_FOUND)
    if dir_edit.editable(slug) is None:
        return error(405, READ_ONLY)  # GET of one row: only where the pk is an int id (the editable ones)
    return _row(slug, pk)


def _run(fn: Any, status: int = 200) -> HttpResponse:
    try:
        with transaction.atomic():
            result = fn()
    except (dir_more.DirError, dir_edit.DirError) as e:
        return error(400, str(e))
    if result is None:
        return error(404, NOT_FOUND)
    return ok(result, status)


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def mechanics(request: HttpRequest) -> HttpResponse:
    """GET mechanics: the two grids. POST mechanics {employee_ids, mechanic: true|false}: the arrows."""
    if not allowed(request, lambda p: p["mechanics"]["view"]):
        return error(403, NO_MECHANICS)
    if request.method == "GET":
        return ok(dir_more.mechanics())
    if not allowed(request, lambda p: p["mechanics"]["edit"]):
        return forbidden()
    body = _json(request)
    if body is None:
        return error(400, "JSON биш хүсэлт байна.")

    def run() -> dict[str, Any]:
        dir_more.set_mechanics(dir_more.parse_ids(body), bool(body.get("mechanic")))
        return dir_more.mechanics()

    return _run(run)


@csrf_exempt
@require_http_methods(["GET", "POST", "PUT", "DELETE"])
@token_required
def car_templates(request: HttpRequest) -> HttpResponse:
    """Хүлээлцэх эд ангиуд: GET ?car_type_id; POST {car_type_id, name}; PUT {car_type_id, old_name, name};
    DELETE {car_type_id, name}. The rows have no id: a row is its (type, name) pair."""
    if request.method == "GET":
        try:
            return ok({"results": dir_more.templates(request.GET.get("car_type_id"))})
        except dir_more.DirError as e:
            return error(400, str(e))
    if not _may_write(request, "car-types"):
        return forbidden()
    body = _json(request)
    if body is None:
        return error(400, "JSON биш хүсэлт байна.")
    if request.method == "POST":
        return _run(lambda: dir_more.add_template(body), 201)
    if request.method == "PUT":
        return _run(lambda: dir_more.rename_template(body))
    return _run(lambda: {"deleted": True} if dir_more.delete_template(body) else None)
