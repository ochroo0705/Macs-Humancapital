"""Editing the directories (all need a token; the rules are in dir_edit.py):

POST           dirs/<slug>        add a row (GET lists them: views.directory)
GET/PUT/DELETE dirs/<slug>/<id>   one row / change the fields sent / delete

A directory that is not editable answers 405 to the writes (its GET stays as it is).
"""

import json
from typing import Any

from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from autoservice import dir_edit
from autoservice.registry import DIRECTORIES
from autoservice.views import allowed, error, forbidden, ok, token_required

NOT_FOUND = "Бичлэг олдсонгүй."
READ_ONLY = "Энэ лавлахыг засах боломжгүй."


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
    """Customers: NEWCUST.pas's codes; the car and work directories: car_ref.pas's (rights.permissions)."""
    key = "customers_write" if slug == "customers" else "dirs_write"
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
