"""Diagnosis templates and reports (all need a token; the rules are in diagnosis.py):

GET/POST          diag/templates[?all=1]            list (archived too with all=1) / add one
GET/PUT/DELETE    diag/templates/<id>               one with its schema / change / delete (archived if it has reports)
POST              diag/templates/<id>/duplicate     copy (the way to change a system template)
GET/POST          diag/reports?from=&to=&plate=&severity=&status=&template=   list / start one (a draft)
GET/PUT/DELETE    diag/reports/<id>                 one with schema and answers / change a draft / delete a draft
POST              diag/reports/<id>/finish          save, check the required items, close
"""

from datetime import date, timedelta
from typing import Any

from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST

from autoservice import diagnosis
from autoservice.views import _body, error, ok, token_required, writes_need

NOT_FOUND = "Бичлэг олдсонгүй."


def _user(request: HttpRequest) -> str:
    return str(request.autoservice_user.username)  # type: ignore[attr-defined]


def _run(fn: Any, *args: Any) -> tuple[Any, HttpResponse | None]:
    try:
        with transaction.atomic():
            return fn(*args), None
    except diagnosis.Locked as e:
        return None, error(409, str(e))
    except diagnosis.DiagError as e:
        return None, error(400, str(e))


def _found(data: Any) -> HttpResponse:
    return error(404, NOT_FOUND) if data is None else ok(data)


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
@writes_need(lambda p, m: p["write"])
def template_list(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        pk, err = _run(diagnosis.create_template, _user(request), _body(request))
        return err or ok(diagnosis.load_template(pk), 201)
    return ok({"results": diagnosis.list_templates(request.GET.get("all") == "1")})


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
@token_required
@writes_need(lambda p, m: p["write"])
def template_item(request: HttpRequest, pk: int) -> HttpResponse:
    if request.method == "DELETE":
        result, err = _run(diagnosis.delete_template, pk)
        if err:
            return err
        return error(404, NOT_FOUND) if result is None else ok({"result": result})
    if request.method == "PUT":
        found, err = _run(diagnosis.update_template, pk, _user(request), _body(request))
        if err:
            return err
        if not found:
            return error(404, NOT_FOUND)
    return _found(diagnosis.load_template(pk))


@csrf_exempt
@require_POST
@token_required
@writes_need(lambda p, m: p["write"])
def template_duplicate(request: HttpRequest, pk: int) -> HttpResponse:
    new, err = _run(diagnosis.duplicate_template, pk, _user(request))
    if err:
        return err
    return error(404, NOT_FOUND) if new is None else ok(diagnosis.load_template(new), 201)


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
@writes_need(lambda p, m: p["write"])
def report_list(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        pk, err = _run(diagnosis.create_report, _user(request), _body(request))
        return err or ok(diagnosis.load_report(pk), 201)
    g = request.GET
    try:
        day_to = date.fromisoformat(g.get("to") or date.today().isoformat())
        day_from = date.fromisoformat(g.get("from") or (day_to - timedelta(days=30)).isoformat())
    except ValueError:
        return error(400, "Огноо буруу байна (YYYY-MM-DD).")
    if day_to < day_from or (day_to - day_from).days > 366:
        return error(400, "Хугацааны муж буруу (дээд тал нь 366 хоног).")
    severity, status = g.get("severity") or None, g.get("status") or None
    if severity and severity not in diagnosis.SEVERITIES or status and status not in ("draft", "done"):
        return error(400, "Шүүлтүүр буруу байна.")
    template = int(g["template"]) if g.get("template", "").isdigit() else None
    return ok({"results": diagnosis.list_reports(day_from, day_to, g.get("plate") or None, severity, status, template)})


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
@token_required
@writes_need(lambda p, m: p["write"])
def report_item(request: HttpRequest, pk: int) -> HttpResponse:
    if request.method == "DELETE":
        found, err = _run(diagnosis.delete_report, pk)
        if err:
            return err
        return HttpResponse(status=204) if found else error(404, NOT_FOUND)
    if request.method == "PUT":
        found, err = _run(diagnosis.update_report, pk, _user(request), _body(request))
        if err:
            return err
        if not found:
            return error(404, NOT_FOUND)
    return _found(diagnosis.load_report(pk))


@csrf_exempt
@require_POST
@token_required
@writes_need(lambda p, m: p["write"])
def report_finish(request: HttpRequest, pk: int) -> HttpResponse:
    found, err = _run(diagnosis.finish_report, pk, _user(request), _body(request))
    if err:
        return err
    return _found(diagnosis.load_report(pk)) if found else error(404, NOT_FOUND)
