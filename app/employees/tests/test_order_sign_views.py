"""The on-screen signing pop-up and its four views (order-signing board, Task 7a): who may open it, what it shows,
what a POST writes, the saved signature pictures and the order pop-up's signing block."""

import base64
import io
from datetime import date
from pathlib import Path

import pytest
from accounts.models import AccessScope, User
from django.contrib.auth.models import Permission
from django.test import Client
from macs.models import Branch
from PIL import Image

from employees.models import Employee, HrOrder, OrderSigning, OrderState
from employees.services import events, macs_writes, orders
from employees.tests.helpers import next_order_number
from employees.tests.test_views import login_as

pytestmark = pytest.mark.django_db

DAY = date(2026, 3, 1)
SIGN_TITLE = "Гарын үсэг зурах"
SAVED_BUTTON = "Баталгаажуулж гарын үсэг зурах"
REDRAW_BUTTON = "Өөр гарын үсэг зурах"
DRAW_ERROR = "Гарын үсгээ зурна уу."
SAVED_MISSING = "Хадгалсан гарын үсэг алга. Шинээр зурна уу."
TEMPLATE_ERROR = "Тушаалын загвар олдсонгүй эсвэл эвдэрсэн байна."
DELETE_QUESTION = "Хадгалсан гарын үсгийг устгах уу?"


def _png(color: tuple[int, int, int, int] = (20, 20, 20, 255)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGBA", (120, 40), color).save(buffer, format="PNG")
    return buffer.getvalue()


def _data_url() -> str:
    return "data:image/png;base64," + base64.b64encode(_png()).decode()


def _grant_sign(user: User) -> User:
    user.user_permissions.add(Permission.objects.get(codename="sign_orders", content_type__app_label="accounts"))
    return User.objects.get(pk=user.pk)


def sign_url(emp: Employee, order: HrOrder) -> str:
    return f"/employees/{emp.pk}/order/{order.pk}/sign/"


def image_url(emp: Employee, order: HrOrder) -> str:
    return f"/employees/{emp.pk}/order/{order.pk}/signing-image/"


def _registered_transfer(emp: Employee, actor: User, number: str = "21", day: date = DAY) -> HrOrder:
    event = events.record(
        emp,
        type="transfer",
        effective=day,
        changes={"department": macs_writes.save_department("Инженер")},
        salary=None,
        reason="",
        note="",
        by=actor,
        order_number=next_order_number(),
    )
    order = HrOrder.objects.get(event=event)
    orders.register(order, number=number, date=day, summary="", issued_by="", by=actor)
    order.refresh_from_db()
    return order


def _client_for(role: str, name: str) -> tuple[Client, User]:
    client = Client()
    user = login_as(client, role, name)
    return client, user


@pytest.fixture
def signer_client(actor: User) -> tuple[Client, User]:
    """An HR user holding the signing switch (HR itself does not hold it by default)."""
    client, user = _client_for("HR", "hr_signer")
    return client, _grant_sign(user)


# --- who may open and sign ----------------------------------------------------------------------------------------


# --- the signing picture of an order -------------------------------------------------------------------------------


# --- the saved signature picture and its delete ----------------------------------------------------------------


# --- the order pop-up's signing block ----------------------------------------------------------------------------


# --- CSRF and the remember tick -------------------------------------------------------------------------------------


# --- review fix wave (2026-11-09): the canvas box, a missing file, a broken template, the salary rule on GET ---------


def _files_under(root: object) -> set[str]:
    base = Path(str(root))
    return {str(path.relative_to(base)) for path in base.rglob("*") if path.is_file()}


def test_signing_post_for_an_employee_outside_the_scope_is_404_and_signs_nothing(hired: Employee, actor: User) -> None:
    order = _registered_transfer(hired, actor)
    north = Branch.objects.create(name="Хойд ханз")
    south = Branch.objects.create(name="Өмнөд ханз")
    client, user = _client_for("HR", "hr_scope_post")
    _grant_sign(user)
    AccessScope.objects.create(user=user, limited=True, branch_ids=[north.pk])
    Employee.objects.filter(pk=hired.pk).update(branch_id=south.pk)
    posted = client.post(sign_url(hired, order), {"mode": "drawn", "signature": _data_url()})
    assert posted.status_code == 404
    assert not OrderSigning.objects.filter(order=order).exists()
    order.refresh_from_db()
    assert order.state == OrderState.REGISTERED
