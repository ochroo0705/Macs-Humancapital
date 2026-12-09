"""Printing the ticked orders of the register as one PDF."""

import re

import pytest
from accounts.models import User

from employees.models import Employee
from employees.services import order_docs

from .test_order_docs import _need_pdf_font, hire_order, hr  # noqa: F401  (hr is a fixture)

pytestmark = pytest.mark.django_db


def _pages(data: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page(?![a-z])", data))


def test_two_orders_make_a_two_page_pdf(hired: Employee, actor: User) -> None:
    _need_pdf_font()
    order = hire_order(hired)
    data, used = order_docs.render_pdf_many([order, order], actor)
    assert data.startswith(b"%PDF-") and _pages(data) == 2 and used == [order, order]
    assert _pages(order_docs.render_pdf(order, actor)) == 1


def test_nothing_to_print_is_an_error(actor: User) -> None:
    with pytest.raises(order_docs.OrderDocError):
        order_docs.render_pdf_many([], actor)
