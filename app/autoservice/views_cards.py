"""Discount card routes (all need a token; writes need `cards_write`, saving is cards_edit.py):

GET/POST   discount-cards                      paged list (?q=, ?voucher=1 for the voucher window, limit, offset);
                                               POST adds one
GET        discount-cards/types                the card types the form offers (-1..-4 and DISCOUNT_HEADER type 9)
GET/PUT/DELETE discount-cards/<id>             one card
GET        discount-cards/<id>/statement       usage log (?from=YYYY-MM-DD&to=YYYY-MM-DD)
POST       discount-cards/<id>/bonus           {amount, date?}: «Бонус оноо нэмж олгох» (bonus collecting cards)
GET/POST   discount-cards/intervals            bonus intervals (DISCOUNT_PERCENT)
PUT/DELETE discount-cards/intervals/<id>
GET/POST   discount-card-configs               card limit settings; PUT/DELETE discount-card-configs/<id> {name}
POST       discount-card-configs/<id>/stores   {store_id, type 0-2, amount, daily}; DELETE .../stores/<detail>
POST       discount-card-configs/stores/<detail>/goods  {ref}; DELETE .../goods/<ref>
"""

from collections.abc import Callable
from datetime import date
from typing import Any

from django.db import DatabaseError, transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from autoservice import cards, cards_edit
from autoservice.registry import DEFAULT_LIMIT, MAX_LIMIT
from autoservice.views import _body, _int, allowed, error, ok, token_required

NOT_FOUND = "Карт олдсонгүй."
# DiscountCustomer.pas qryDiscardBeforeEdit / BeforeInsert / RecordDelete
NO_WRITE = {"POST": "Та мэдээлэл шинээр оруулах эрхгүй!", "PUT": "Та мэдээлэл засах эрхгүй!"}
NO_DELETE = "Та мэдээлэл устгах эрхгүй!"


def _write(request: HttpRequest, fn: Callable[[], Any], missing: str = NOT_FOUND) -> Any:
    """Runs a write in a transaction: the result, or an HttpResponse with the error."""
    if not allowed(request, lambda p: p["cards_write"]):
        return error(403, NO_DELETE if request.method == "DELETE" else NO_WRITE.get(request.method or "", NO_DELETE))
    try:
        with transaction.atomic():
            return fn()
    except cards_edit.CardError as e:
        return error(400, str(e))
    except LookupError:
        return error(404, missing)
    except DatabaseError as e:
        lines = [x for x in str(e).splitlines() if x.strip()]
        return error(400, f"Хадгалж чадсангүй: {lines[-1] if lines else e.__class__.__name__}")


def _done(result: Any, then: Callable[[Any], HttpResponse]) -> HttpResponse:
    return result if isinstance(result, HttpResponse) else then(result)


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def card_list(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        body = _body(request)
        return _done(_write(request, lambda: cards_edit.save_card(body)), lambda pk: ok(cards.load(pk), status=201))
    limit = _int(request.GET.get("limit"), DEFAULT_LIMIT, 1, MAX_LIMIT)
    offset = _int(request.GET.get("offset"), 0, 0, 10_000_000)
    voucher = request.GET.get("voucher") in ("1", "true")
    rows, total = cards.listing(request.GET.get("q", "").strip(), limit, offset, voucher)
    return ok({"count": total, "limit": limit, "offset": offset, "results": rows})


@require_GET
@token_required
def card_types(request: HttpRequest) -> JsonResponse:
    return ok({"results": cards_edit.card_types()})


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
@token_required
def card_detail(request: HttpRequest, pk: int) -> HttpResponse:
    if request.method == "PUT":
        body = _body(request)
        return _done(_write(request, lambda: cards_edit.save_card(body, pk)), lambda _: ok(cards.load(pk)))
    if request.method == "DELETE":
        return _done(_write(request, lambda: cards_edit.delete_card(pk)), lambda _: HttpResponse(status=204))
    card = cards.load(pk)
    return error(404, NOT_FOUND) if card is None else ok(card)


@csrf_exempt
@require_http_methods(["POST"])
@token_required
def card_bonus(request: HttpRequest, pk: int) -> HttpResponse:
    body = _body(request)
    return _done(_write(request, lambda: cards_edit.add_bonus(pk, body)), lambda _: ok(cards.load(pk), status=201))


def _day(value: str) -> str | None:
    try:
        return date.fromisoformat(value).isoformat() if value else ""
    except ValueError:
        return None


@require_GET
@token_required
def card_statement(request: HttpRequest, pk: int) -> JsonResponse:
    start, end = _day(request.GET.get("from", "")), _day(request.GET.get("to", ""))
    if start is None or end is None:
        return error(400, "Огноо YYYY-MM-DD хэлбэртэй байх ёстой.")
    if cards.load(pk) is None:
        return error(404, NOT_FOUND)
    return ok({"results": cards.statement(pk, start, end)})


INTERVAL_MISSING = "Интервал олдсонгүй."
CONFIG_MISSING = "Тохиргоо олдсонгүй."


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def card_intervals(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        body = _body(request)
        result = _write(request, lambda: cards_edit.save_interval(body), INTERVAL_MISSING)
        return _done(result, lambda _: ok({"results": cards.intervals()}, status=201))
    return ok({"results": cards.intervals()})


@csrf_exempt
@require_http_methods(["PUT", "DELETE"])
@token_required
def card_interval(request: HttpRequest, pk: int) -> HttpResponse:
    if request.method == "DELETE":
        result = _write(request, lambda: cards_edit.delete_interval(pk), INTERVAL_MISSING)
    else:
        body = _body(request)
        result = _write(request, lambda: cards_edit.save_interval(body, pk), INTERVAL_MISSING)
    return _done(result, lambda _: ok({"results": cards.intervals()}))


def _configs(status: int = 200) -> JsonResponse:
    return ok({"results": cards.configs()}, status=status)


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def card_configs(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        body = _body(request)
        return _done(_write(request, lambda: cards_edit.save_config(body), CONFIG_MISSING), lambda _: _configs(201))
    return _configs()


@csrf_exempt
@require_http_methods(["PUT", "DELETE"])
@token_required
def card_config(request: HttpRequest, pk: int) -> HttpResponse:
    if request.method == "DELETE":
        result = _write(request, lambda: cards_edit.delete_config(pk), CONFIG_MISSING)
    else:
        body = _body(request)
        result = _write(request, lambda: cards_edit.save_config(body, pk), CONFIG_MISSING)
    return _done(result, lambda _: _configs())


@csrf_exempt
@require_http_methods(["POST"])
@token_required
def card_config_stores(request: HttpRequest, pk: int) -> HttpResponse:
    body = _body(request)
    return _done(_write(request, lambda: cards_edit.add_store(pk, body), CONFIG_MISSING), lambda _: _configs(201))


@csrf_exempt
@require_http_methods(["DELETE"])
@token_required
def card_config_store(request: HttpRequest, pk: int, detail: int) -> HttpResponse:
    return _done(_write(request, lambda: cards_edit.delete_store(detail), CONFIG_MISSING), lambda _: _configs())


@csrf_exempt
@require_http_methods(["POST"])
@token_required
def card_config_goods(request: HttpRequest, detail: int) -> HttpResponse:
    body = _body(request)
    return _done(_write(request, lambda: cards_edit.add_good(detail, body), CONFIG_MISSING), lambda _: _configs(201))


@csrf_exempt
@require_http_methods(["DELETE"])
@token_required
def card_config_good(request: HttpRequest, detail: int, ref: int) -> HttpResponse:
    return _done(_write(request, lambda: cards_edit.delete_good(detail, ref), CONFIG_MISSING), lambda _: _configs())
