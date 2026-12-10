"""Захиалгын модуль routes (all need a token; orders.py has the rules):

GET orders/access                                 the user's type in the module (ENQ_UTYPE) and branch
GET orders/refs                                   customers, parts (ITEMNAMES), branches
GET orders?type&from&to&status                    Захиалгын жагсаалт
GET orders/ids?type=1|2                           order ids for moving between orders
GET orders/approved-sales                         sale orders a purchase order may serve
POST orders?type=1|2, GET/PUT/DELETE orders/<id>  purchase / sale orders
POST orders/<id>/approve, orders/<id>/cancel      Батлах / Цуцлах
GET shipments?from&to&status, GET shipments/ids, GET shipments/orders
POST shipments, GET/PUT/DELETE shipments/<id>, POST shipments/<id>/depart | arrive
GET orders/members, PUT orders/members/<user_name> {utype}      EnqSecurity
GET orders/reports/status | top | payment?from&to&type&line_status
"""

from collections.abc import Callable
from typing import Any

from django.db import DatabaseError, transaction
from django.http import HttpRequest, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from autoservice import orders, tokens
from autoservice.orders import NotFound, OrderError
from autoservice.views import _body, allowed, error, ok, token_required

# The desktop's message when an order window is opened without g / j / all (car_main.pas MenuItemClick, sic).
NO_WINDOW = "Та үнийн санал засах эрхгүй!"
NO_SHIPMENTS = "Та ачилтын бүртгэл харах эрхгүй!"


def _user(request: HttpRequest) -> str:
    u: tokens.TokenUser = request.autoservice_user  # type: ignore[attr-defined]
    return u.username


def _guard(request: HttpRequest, msg: str = NO_WINDOW) -> HttpResponse | None:
    if not allowed(request, lambda p: p["orders"]["view"]):
        return error(403, msg)
    if request.method not in ("GET", "HEAD") and not allowed(request, lambda p: p["orders"]["edit"]):
        return error(403, orders.NO_EDIT)
    return None


def _access(request: HttpRequest) -> orders.Access:
    acc = orders.access(_user(request))
    if not allowed(request, lambda p: p["orders"]["edit"]):  # j: the boss of the program reads only
        return orders.Access(orders.BOSS, acc.branch_id)
    return acc


def _run(fn: Callable[[], Any], status: int = 200) -> HttpResponse:
    try:
        with transaction.atomic():
            result = fn()
    except OrderError as e:
        return error(400, str(e))
    except NotFound:
        return error(404, "Гүйлгээ олдохгүй байна!")
    except DatabaseError as e:
        lines = [x for x in str(e).splitlines() if x.strip()]
        return error(400, f"Хадгалж чадсангүй: {lines[-1] if lines else e.__class__.__name__}")
    if result is None:
        return HttpResponse(status=204)
    return ok(result, status=status)


def _query(fn: Callable[[], Any]) -> HttpResponse:
    try:
        return ok(fn())
    except OrderError as e:
        return error(400, str(e))
    except NotFound:
        return error(404, "Гүйлгээ олдохгүй байна!")


def _qtype(value: Any) -> int:
    if str(value) not in ("1", "2"):
        raise OrderError("Захиалгын төрөл (type) 1 эсвэл 2 байна.")
    return int(value)


@require_GET
@token_required
def access_view(request: HttpRequest) -> HttpResponse:
    if refused := _guard(request):
        return refused
    acc = _access(request)
    return ok({"utype": acc.utype, "general": acc.general, "boss": acc.boss, "branch_id": acc.branch_id})


@require_GET
@token_required
def refs(request: HttpRequest) -> HttpResponse:
    if refused := _guard(request):
        return refused
    return ok(orders.refs())


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def order_list(request: HttpRequest) -> HttpResponse:
    if refused := _guard(request):
        return refused
    if request.method == "GET":
        return _query(lambda: {"results": orders.listing(request.GET.dict())})
    body, user, acc = _body(request), _user(request), _access(request)

    def create() -> dict[str, Any]:
        qtype = _qtype(request.GET.get("type") or body.get("qtype"))
        return orders.load(orders.create(orders.parse(body, qtype), qtype, acc, user))

    return _run(create, 201)


@require_GET
@token_required
def order_ids(request: HttpRequest) -> HttpResponse:
    if refused := _guard(request):
        return refused
    return _query(lambda: {"results": orders.ids(_qtype(request.GET.get("type")))})


@require_GET
@token_required
def approved_sales(request: HttpRequest) -> HttpResponse:
    if refused := _guard(request):
        return refused
    return ok({"results": orders.approved_sales()})


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
@token_required
def order_item(request: HttpRequest, pk: int) -> HttpResponse:
    if refused := _guard(request):
        return refused
    if request.method == "GET":
        return _query(lambda: orders.load(pk))
    acc = _access(request)
    if request.method == "DELETE":
        return _run(lambda: orders.delete(pk, acc))
    body = _body(request)

    def update() -> dict[str, Any]:
        qtype = orders.load(pk)["qtype"]
        orders.update(pk, orders.parse(body, qtype), qtype, acc)
        return orders.load(pk)

    return _run(update)


@csrf_exempt
@require_http_methods(["POST"])
@token_required
def order_action(request: HttpRequest, pk: int, action: str) -> HttpResponse:
    if refused := _guard(request):
        return refused
    acc = _access(request)
    new = {"approve": 1, "cancel": 2}.get(action)
    if new is None:
        return error(404, "Үйлдэл олдсонгүй.")

    def run() -> dict[str, Any]:
        orders.set_status(pk, new, acc)
        return orders.load(pk)

    return _run(run)


@csrf_exempt
@require_http_methods(["GET", "POST"])
@token_required
def ship_list(request: HttpRequest) -> HttpResponse:
    if refused := _guard(request, NO_SHIPMENTS):
        return refused
    if request.method == "GET":
        return _query(lambda: {"results": orders.ship_listing(request.GET.dict())})
    body, acc = _body(request), _access(request)
    return _run(lambda: orders.ship_load(orders.ship_create(orders.ship_parse(body), acc)), 201)


@require_GET
@token_required
def ship_ids(request: HttpRequest) -> HttpResponse:
    if refused := _guard(request, NO_SHIPMENTS):
        return refused
    return ok({"results": orders.ship_ids()})


@require_GET
@token_required
def ship_orders(request: HttpRequest) -> HttpResponse:
    if refused := _guard(request, NO_SHIPMENTS):
        return refused
    return ok({"results": orders.purchase_orders()})


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
@token_required
def ship_item(request: HttpRequest, pk: int) -> HttpResponse:
    if refused := _guard(request, NO_SHIPMENTS):
        return refused
    if request.method == "GET":
        return _query(lambda: orders.ship_load(pk))
    acc = _access(request)
    if request.method == "DELETE":
        return _run(lambda: orders.ship_delete(pk, acc))
    body = _body(request)

    def update() -> dict[str, Any]:
        orders.ship_update(pk, orders.ship_parse(body), acc)
        return orders.ship_load(pk)

    return _run(update)


@csrf_exempt
@require_http_methods(["POST"])
@token_required
def ship_action(request: HttpRequest, pk: int, action: str) -> HttpResponse:
    if refused := _guard(request, NO_SHIPMENTS):
        return refused
    acc = _access(request)
    new = {"depart": 1, "arrive": 2}.get(action)
    if new is None:
        return error(404, "Үйлдэл олдсонгүй.")

    def run() -> dict[str, Any]:
        orders.ship_status(pk, new, acc)
        return orders.ship_load(pk)

    return _run(run)


@require_GET
@token_required
def member_list(request: HttpRequest) -> HttpResponse:
    if refused := _guard(request):
        return refused
    return ok(orders.members())


@csrf_exempt
@require_http_methods(["PUT"])
@token_required
def member_item(request: HttpRequest, user_name: str) -> HttpResponse:
    if refused := _guard(request):
        return refused
    body = _body(request)
    return _run(lambda: orders.set_member(user_name, body.get("utype")))


@require_GET
@token_required
def report(request: HttpRequest, name: str) -> HttpResponse:
    if refused := _guard(request):
        return refused
    fn = {"status": orders.status_report, "top": orders.top_report, "payment": orders.payment_report}.get(name)
    if fn is None:
        return error(404, "Тайлан олдсонгүй.")
    return _query(lambda: {"results": fn(request.GET.dict())})
