"""The pop-up that explains the order template placeholders keeps in step with the placeholders themselves."""


import pytest

from employees.models import OrderType
from employees.services import order_docs

pytestmark = pytest.mark.django_db


def test_every_placeholder_has_a_meaning_and_no_extra() -> None:
    assert [name for _group, name, _text in order_docs.PLACEHOLDER_HELP] == list(order_docs.PLACEHOLDERS)
    assert all(text.strip() for _group, _name, text in order_docs.PLACEHOLDER_HELP)


@pytest.mark.parametrize("order_type", list(OrderType))
def test_each_order_type_lists_only_what_its_starter_template_can_use(order_type: OrderType) -> None:
    from docxtpl import DocxTemplate

    listed = set(order_docs.placeholders_for(order_type))
    assert listed <= set(order_docs.PLACEHOLDERS)
    used = DocxTemplate(str(order_docs.starter_path(order_type))).get_undeclared_template_variables()
    assert set(used) <= listed  # the bundled template uses nothing the page does not list


def test_every_placeholder_has_a_short_label() -> None:
    assert set(order_docs.PLACEHOLDER_LABELS) == set(order_docs.PLACEHOLDERS)
    for name, label in order_docs.PLACEHOLDER_LABELS.items():
        assert label.strip(), name
        assert len(label) <= 30, name
