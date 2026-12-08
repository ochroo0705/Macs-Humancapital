"""Online booking, staff side (all need a token; the rules are in bookings.py):

GET            bookings/branches                  branches and whether online booking is set up / on
GET/PUT        bookings/settings/<branch>         settings, weekly hours, day-offs (PUT: the parts sent)
GET/POST       bookings/services?branch=<id>      works offered online / add one
PUT/DELETE     bookings/services/<id>             change / remove one
GET            bookings/slots?branch=&date=&works=1,2&minutes=   the day's time grid with taken places
GET/POST       bookings?branch=&from=&to=&status=  list / take a booking (phone, desk)
GET/PUT        bookings/<id>                      one booking with works and history / status, master, lift, note
GET            bookings/employees                 masters to assign
"""

from datetime import date, timedelta
from typing import Any

from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from autoservice import bookings
from autoservice.views import _body, error, ok, token_required, writes_need

NOT_FOUND = "Бичлэг олдсонгүй."
NO_BRANCH = "Ийм салбар олдсонгүй."


def _user(request: HttpRequest) -> str:
    return str(request.autoservice_user.username)  # type: ignore[attr-defined]


def _q_int(request: HttpRequest, key: str) -> int | None:
    value = request.GET.get(key, "").strip()
    return int(value) if value.isdigit() else None


def _run(fn: Any, *args: Any) -> Any:
    """fn(*args) in one transaction; BookingError -> (None, 400 answer)."""
    try:
        with transaction.atomic():
            return fn(*args), None
    except bookings.BookingError as e:
        return None, error(400, str(e))


@csrf_exempt
@require_GET
@token_required
def branch_list(request: HttpRequest) -> HttpResponse:
    return ok({"results": bookings.branches()})


@csrf_exempt
@require_GET
@token_required
def employee_list(request: HttpRequest) -> HttpResponse:
    return ok({"results": bookings.employees()})


@csrf_exempt
@require_http_methods(["GET", "PUT"])
@token_required
@writes_need(lambda p, m: p["write"])
def branch_settings(request: HttpRequest, branch: int) -> HttpResponse:
    if request.method == "PUT":
        saved, err = _run(bookings.save_settings, branch, _user(request), _body(request))
        if err:
            return err
        if not saved:
            return error(404, NO_BRANCH)
    data = bookings.load_settings(branch)
    return error(404, NO_BRANCH) if data is None else ok(data)


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
@writes_need(lambda p, m: p["write"])
def service_list(request: HttpRequest) -> HttpResponse:
    branch = _q_int(request, "branch")
    if branch is None:
        return error(400, "Салбар (branch) заана уу.")
    if request.method == "POST":
        pk, err = _run(bookings.add_service, branch, _user(request), _body(request))
        return err or ok(bookings.load_service(pk), 201)
    return ok({"results": bookings.services(branch, active_only=request.GET.get("active") == "1")})


@csrf_exempt
@require_http_methods(["PUT", "DELETE"])
@token_required
@writes_need(lambda p, m: p["write"])
def service_item(request: HttpRequest, pk: int) -> HttpResponse:
    if request.method == "DELETE":
        with transaction.atomic():
            deleted = bookings.delete_service(pk)
        return HttpResponse(status=204) if deleted else error(404, NOT_FOUND)
    found, err = _run(bookings.update_service, pk, _body(request))
    if err:
        return err
    return ok(bookings.load_service(pk)) if found else error(404, NOT_FOUND)


@csrf_exempt
@require_GET
@token_required
def slot_list(request: HttpRequest) -> HttpResponse:
    branch = _q_int(request, "branch")
    if branch is None:
        return error(400, "Салбар (branch) заана уу.")
    try:
        day = bookings.parse_day(request.GET.get("date") or date.today().isoformat())
    except bookings.BookingError as e:
        return error(400, str(e))
    works = [int(w) for w in request.GET.get("works", "").split(",") if w.strip().isdigit()]
    minutes = _q_int(request, "minutes")
    data = bookings.slots(branch, day, works, minutes if minutes and 5 <= minutes <= 1440 else None, staff=True)
    return error(404, "Энэ салбарт онлайн захиалгын тохиргоо хийгдээгүй байна.") if data is None else ok(data)


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
@writes_need(lambda p, m: p["write"])
def booking_list(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        pk, err = _run(bookings.create_booking, _user(request), _body(request), True)
        return err or ok(bookings.load_booking(pk), 201)
    try:
        day_from = bookings.parse_day(request.GET.get("from") or date.today().isoformat())
        day_to = bookings.parse_day(request.GET.get("to") or (day_from + timedelta(days=6)).isoformat())
    except bookings.BookingError as e:
        return error(400, str(e))
    if day_to < day_from or (day_to - day_from).days > 92:
        return error(400, "Хугацааны муж буруу (дээд тал нь 92 хоног).")
    status = request.GET.get("status") or None
    if status and status not in bookings.STATUSES:
        return error(400, "Төлөв буруу байна.")
    return ok({"results": bookings.list_bookings(_q_int(request, "branch"), day_from, day_to, status)})


@csrf_exempt
@require_http_methods(["GET", "PUT"])
@token_required
@writes_need(lambda p, m: p["write"])
def booking_item(request: HttpRequest, pk: int) -> HttpResponse:
    if request.method == "PUT":
        found, err = _run(bookings.change_booking, pk, _user(request), _body(request))
        if err:
            return err
        if not found:
            return error(404, NOT_FOUND)
    row = bookings.load_booking(pk)
    return error(404, NOT_FOUND) if row is None else ok(row)
