"""Aggregate repair routes (all under /api/autoservice/, all need a token):

GET/POST  repairs                       list (filters: status, mode, plate, org, q, from, to, date_field=in|out)
                                        / create a not-started card
GET/PUT/DELETE  repairs/<id>            open / rewrite / delete (refused once finished or paid)
POST      repairs/<id>/start            not started -> started
POST      repairs/<id>/finish           set the exit date and finish (the database checks mechanics and payment)
POST      repairs/<id>/undo             reopen a finished card (Буцаах; the `all` right, no e-barimt)
POST      repairs/<id>/payments         record a payment;  DELETE repairs/<id>/payments/<journal id>
GET/POST/DELETE repairs/<id>/discount-card  read a discount card (?card_no=&code=; without card_no: is the code
                                        asked) / put it on ({card_no, code, used}) / take it off (card_discount.py)
GET/PUT   repairs/<id>/act              the vehicle handover act (acts.py);  GET .../act/template  the car type's
                                        usual items;  POST .../act/accept  approve it (no changes after that)
GET       payment-methods               the payment methods of the user (pay_accounts.py)
"""

import json
from datetime import datetime
from typing import Any

from django.db import DatabaseError, connection, transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from autoservice import acts, card_discount, card_prices, pay_accounts, repairs, rights, tokens
from autoservice.quotes import QuoteError
from autoservice.registry import DEFAULT_LIMIT, MAX_LIMIT
from autoservice.views import _int, allowed, enforced, error, forbidden, ok, rights_of, token_required

FILTERS = ("status", "mode", "plate", "org", "q", "from", "to", "date_field")
NOT_FOUND = "Засварын карт олдсонгүй."


def _body(request: HttpRequest) -> dict[str, Any] | None:
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _user(request: HttpRequest) -> str:
    u: tokens.TokenUser = request.autoservice_user  # type: ignore[attr-defined]
    return u.username


def _refused(e: QuoteError) -> JsonResponse:
    return error(409 if isinstance(e, repairs.RepairLocked) else 400, str(e))


def _run(action: Any) -> HttpResponse:
    """Run `action` in one transaction; a refusal (ours or the database's) rolls everything back."""
    try:
        with transaction.atomic():
            return action()  # type: ignore[no-any-return]
    except QuoteError as e:  # RepairError too: the checks shared with quotes raise the base class
        return _refused(e)
    except DatabaseError as e:
        return _refused(repairs.db_error(e))


def _shop(kind: int) -> str:
    return "body" if kind == repairs.BODY else "aggregate"


def _may_view(request: HttpRequest, kind: int) -> bool:
    """The shop's cards are shown to this user (rights.permissions: mnAggregCards / mnKuzovCards)."""
    return allowed(request, lambda p: p[_shop(kind)]["view"])


def _may_edit(request: HttpRequest, pk: int | None, kind: int, pay: bool = False) -> bool:
    """May this user change the card (or a new one), or with `pay` take a payment on it? A card that does not exist
    passes: the route answers 404 itself."""
    if not enforced():
        return True
    reg_user = None
    if pk is not None:
        found, reg_user = repairs.registered_by(pk, kind)
        if not found:
            return True
    check = rights.can_pay if pay else rights.can_edit_card
    return check(rights_of(request), kind, reg_user, _user(request))


def _full(pk: int, status: int = 200, kind: int = repairs.AGGREGATE) -> HttpResponse:
    card = repairs.load(pk, kind)
    if card is None:
        return error(404, NOT_FOUND)
    response = ok(card)
    response.status_code = status
    return response


def _list(request: HttpRequest, kind: int) -> HttpResponse:
    limit = _int(request.GET.get("limit"), DEFAULT_LIMIT, 1, MAX_LIMIT)
    offset = _int(request.GET.get("offset"), 0, 0, 10_000_000)
    filters = {k: request.GET.get(k, "").strip() for k in FILTERS if request.GET.get(k, "").strip()}
    try:
        rows, total = repairs.listing(filters, limit, offset, kind)
    except QuoteError as e:  # a date that is not YYYY-MM-DD
        return error(400, str(e))
    if request.GET.get("expand") == "1":  # whole cards (works, parts, payments) for the report windows
        rows = repairs.load_many([r["id"] for r in rows], kind)
    return ok({"count": total, "limit": limit, "offset": offset, "results": rows})


def _save(request: HttpRequest, pk: int | None, kind: int) -> HttpResponse:
    if not _may_edit(request, pk, kind):
        return forbidden()
    body = _body(request)
    if body is None:
        return error(400, "JSON биш хүсэлт байна.")

    def action() -> HttpResponse:
        data = repairs.parse(body, kind)
        if enforced():
            stored = None if pk is None else repairs.load(pk, kind)
            if pk is not None and stored is None:
                return error(404, NOT_FOUND)
            default_expense = repairs.default_expense_account(kind) if pk is None and data["internal"] else ""
            refusal = repairs.header_refusal(data, stored, rights.permissions(rights_of(request)), default_expense)
            if refusal:
                return error(403, refusal)
        if pk is None:
            return _full(repairs.create(data, _user(request)), 201, kind)
        return _full(pk, 200, kind) if repairs.replace(pk, data, _user(request)) else error(404, NOT_FOUND)

    return _run(action)


# Every route exists twice: aggregate repairs (repairs/...) and body repairs (body-repairs/...); urls.py passes `kind`.
@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def repair_list(request: HttpRequest, kind: int = repairs.AGGREGATE) -> HttpResponse:
    if not _may_view(request, kind):
        return forbidden()
    return _list(request, kind) if request.method == "GET" else _save(request, None, kind)


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
@token_required
def repair_detail(request: HttpRequest, pk: int, kind: int = repairs.AGGREGATE) -> HttpResponse:
    if not _may_view(request, kind):
        return forbidden()
    if request.method == "GET":
        return _full(pk, 200, kind)
    if request.method == "PUT":
        return _save(request, pk, kind)
    if not _may_edit(request, pk, kind):
        return forbidden()
    return _run(lambda: HttpResponse(status=204) if repairs.delete(pk, kind) else error(404, NOT_FOUND))


@csrf_exempt
@require_POST
@token_required
def repair_start(request: HttpRequest, pk: int, kind: int = repairs.AGGREGATE) -> HttpResponse:
    if not (_may_view(request, kind) and _may_edit(request, pk, kind)):
        return forbidden()
    return _run(lambda: _full(pk, 200, kind) if repairs.start(pk, kind) else error(404, NOT_FOUND))


@csrf_exempt
@require_POST
@token_required
def repair_finish(request: HttpRequest, pk: int, kind: int = repairs.AGGREGATE) -> HttpResponse:
    if not (_may_view(request, kind) and _may_edit(request, pk, kind)):
        return forbidden()
    body = _body(request) or {}

    def action() -> HttpResponse:
        when = repairs._when(body["date_out"]) if body.get("date_out") else None
        return _full(pk, 200, kind) if repairs.finish(pk, when, kind) else error(404, NOT_FOUND)

    return _run(action)


@csrf_exempt
@require_http_methods(["GET", "POST", "DELETE"])
@token_required
def repair_discount_card(request: HttpRequest, pk: int, kind: int = repairs.AGGREGATE) -> HttpResponse:
    """The desktop's «Хөнгөлөлтийн карт» window (F9): whoever may edit the card may use it."""
    if not (_may_view(request, kind) and _may_edit(request, pk, kind)):
        return forbidden()
    if request.method == "GET":
        card_no = request.GET.get("card_no", "").strip()
        if not card_no:
            return _run(lambda: ok({"asks_code": card_discount.asks_code()}))

        def read() -> HttpResponse:
            found = card_discount.lookup(pk, kind, card_no, request.GET.get("code", ""))
            return error(404, NOT_FOUND) if found is None else ok(found)

        return _run(read)
    if request.method == "DELETE":
        return _run(lambda: _full(pk, 200, kind) if card_discount.remove(pk, kind) else error(404, NOT_FOUND))
    body = _body(request)
    if body is None:
        return error(400, "JSON биш хүсэлт байна.")
    try:
        used = float(body.get("used") or 0)
    except (TypeError, ValueError):
        return error(400, "Ашиглах дүн тоо байх ёстой.")
    card_no, code = str(body.get("card_no") or ""), str(body.get("code") or "")
    return _run(
        lambda: _full(pk, 200, kind) if card_discount.apply(pk, kind, card_no, code, used) else error(404, NOT_FOUND)
    )


@csrf_exempt
@require_POST
@token_required
def repair_undo(request: HttpRequest, pk: int, kind: int = repairs.AGGREGATE) -> HttpResponse:
    """ "Буцаах": reopen a finished card; the desktop allows it with the `all` right only (order_aggreg.pas:4445)."""
    if not (_may_view(request, kind) and allowed(request, lambda p: p["undo"])):
        return forbidden()
    return _run(lambda: _full(pk, 200, kind) if repairs.undo(pk, kind) else error(404, NOT_FOUND))


@csrf_exempt
@require_POST
@token_required
def repair_promotions(request: HttpRequest, pk: int) -> HttpResponse:
    """«Урамшуулал»: recount the aggregate card's promotional works (promo_works); its work lines change, so the
    card's edit right is needed (qryServJobsBeforeInsert / BeforeEdit). Body cards have no such button."""
    kind = repairs.AGGREGATE
    if not (_may_view(request, kind) and _may_edit(request, pk, kind)):
        return forbidden()
    return _run(lambda: _full(pk, 200, kind) if repairs.refresh_promotions(pk) else error(404, NOT_FOUND))


@csrf_exempt
@require_POST
@token_required
def repair_pay(request: HttpRequest, pk: int, kind: int = repairs.AGGREGATE) -> HttpResponse:
    if not (_may_view(request, kind) and _may_edit(request, pk, kind, pay=True)):
        return forbidden()
    body = _body(request)
    if body is None:
        return error(400, "JSON биш хүсэлт байна.")

    def action() -> HttpResponse:
        # One transaction for all lines: a split payment is recorded whole or not at all.
        for line in repairs.payment_lines(body):
            repairs.pay(pk, line, _user(request), kind)
        return _full(pk, 201, kind)

    return _run(action)


@csrf_exempt
@require_http_methods(["DELETE"])
@token_required
def repair_payment(request: HttpRequest, pk: int, journal_id: int, kind: int = repairs.AGGREGATE) -> HttpResponse:
    if not (_may_view(request, kind) and _may_edit(request, pk, kind)):
        return forbidden()
    if enforced():
        found, writer = repairs.payment_user(pk, journal_id)
        if found and not rights.can_change_payment(rights_of(request), writer, _user(request)):
            return forbidden()
    return _run(
        lambda: HttpResponse(status=204)
        if repairs.remove_payment(pk, journal_id, kind)
        else error(404, "Төлбөр олдсонгүй.")
    )


@require_GET
@token_required
def repair_journal(request: HttpRequest, kind: int = repairs.AGGREGATE) -> HttpResponse:
    if not _may_view(request, kind):
        return forbidden()
    filters = {k: request.GET.get(k, "").strip() for k in ("from", "to") if request.GET.get(k, "").strip()}
    limit = _int(request.GET.get("limit"), 5000, 1, 20000)
    return _run(lambda: ok({"results": repairs.journal(filters, limit, kind)}))


@require_GET
@token_required
def payment_methods(request: HttpRequest) -> JsonResponse:
    """The user's payment methods (pay_accounts). A user without a cash account gets none and the reason, not an
    error: the card screen loads this with everything else and must still open."""
    try:
        return ok({"results": repairs.pay_methods(_user(request))})
    except pay_accounts.AccountError as e:
        return ok({"results": [], "problem": str(e)})


@require_GET
@token_required
def price_lists(request: HttpRequest) -> HttpResponse:
    """The customer's price lists a card dated `date` (default today) may use: the card's «Зарах үнэ» choice
    (card_prices.price_lists). `auto` is the one the desktop picks by itself, when there is only one."""
    if not (_may_view(request, repairs.AGGREGATE) or _may_view(request, repairs.BODY)):
        return forbidden()
    customer = _int(request.GET.get("customer_id"), 0, 0, 2_000_000_000)
    raw = request.GET.get("date", "").strip()
    try:
        when = repairs._when(raw) if raw else datetime.now()
    except QuoteError as e:
        return error(400, str(e))
    with connection.cursor() as c:
        lists = card_prices.price_lists(c, customer or None, when)
    return ok({"results": lists, "auto": card_prices.auto_list(lists)})


# ---- the vehicle handover act of a card (Машин хүлээлцэх акт), see acts.py ----
ACT_NOT_FOUND = NOT_FOUND


def _act(pk: int, kind: int, status: int = 200) -> HttpResponse:
    act = acts.load(pk, kind)
    if act is None:
        return error(404, ACT_NOT_FOUND)
    response = ok(act)
    response.status_code = status
    return response


@csrf_exempt
@require_http_methods(["GET", "PUT"])
@token_required
def repair_act(request: HttpRequest, pk: int, kind: int = repairs.AGGREGATE) -> HttpResponse:
    """GET: the act; PUT {"items": [{name, qty, note, note2, checked}], "other": {date, note, front, side}}:
    rewrite its items and the "Бусад мэдээлэл" fields sent (each part only when present; pictures as data: URLs,
    null removes one)."""
    if not _may_view(request, kind):
        return forbidden()
    if request.method == "GET":
        return _act(pk, kind)
    if not _may_edit(request, pk, kind):
        return forbidden()
    body = _body(request)
    if body is None:
        return error(400, "JSON биш хүсэлт байна.")
    return _run(
        lambda: _act(pk, kind)
        if acts.save(pk, acts.parse(body), acts.parse_other(body), kind)
        else error(404, ACT_NOT_FOUND)
    )


@csrf_exempt
@require_GET
@token_required
def repair_act_template(request: HttpRequest, pk: int, kind: int = repairs.AGGREGATE) -> HttpResponse:
    """The usual items of the card's car type (CAR_TEMPLATE), for "Загвар татах"."""
    if not _may_view(request, kind):
        return forbidden()
    names = acts.template(pk, kind)
    return error(404, ACT_NOT_FOUND) if names is None else ok({"items": names})


@csrf_exempt
@require_POST
@token_required
def repair_act_accept(request: HttpRequest, pk: int, kind: int = repairs.AGGREGATE) -> HttpResponse:
    """Approve the act (Батлах): after this it is not changed any more."""
    if not (_may_view(request, kind) and _may_edit(request, pk, kind)):
        return forbidden()
    return _run(lambda: _act(pk, kind) if acts.accept(pk, kind) else error(404, ACT_NOT_FOUND))
