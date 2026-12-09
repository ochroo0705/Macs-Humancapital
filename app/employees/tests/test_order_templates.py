"""The install's own order templates (D-053): upload check, sandbox, fallback to the bundled starter, admin page."""

import importlib
import io
from pathlib import Path
from typing import Any

import pytest
from accounts.models import User
from django.core.files.base import ContentFile
from docx import Document

from employees.models import CompanySettings, Employee, HrOrder, OrderTemplate, OrderType
from employees.services import order_docs


pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def private_files(settings: Any, tmp_path: Path) -> None:
    settings.ORDER_FILES_ROOT = tmp_path


def docx_with(*paragraphs: str) -> bytes:
    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def text_of(data: bytes) -> str:
    return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)


def hire_order(emp: Employee) -> HrOrder:
    return HrOrder.objects.get(employee=emp, is_hire=True)


def upload(order_type: OrderType, data: bytes) -> None:
    row, _ = OrderTemplate.objects.get_or_create(order_type=order_type.value)
    row.file.save("mine.docx", ContentFile(data))


def test_placeholders_are_exactly_what_the_context_fills(hired: Employee, actor: User) -> None:
    assert set(order_docs.PLACEHOLDERS) == set(order_docs.build_context(hire_order(hired), actor))


@pytest.mark.parametrize("order_type", list(OrderType))
def test_bundled_starters_pass_the_upload_check(order_type: OrderType) -> None:
    assert order_docs.check_template(order_docs.starter_path(order_type).read_bytes()) == []


def test_check_refuses_what_is_not_a_template() -> None:
    assert order_docs.check_template(b"not a word file")
    assert "secret" in order_docs.check_template(docx_with("{{ secret }}"))[0]
    assert order_docs.check_template(docx_with("{% if %}"))  # broken tag
    assert order_docs.check_template(docx_with("{{ company_name }} № {{ order_number }}")) == []


def test_template_cannot_reach_python_internals() -> None:
    assert order_docs.check_template(docx_with("{{ order_number.__class__.__mro__ }}"))


def test_an_uploaded_template_is_used_and_the_starter_is_the_fallback(hired: Employee, actor: User) -> None:
    order = hire_order(hired)
    assert "ТУШААЛ" in text_of(order_docs.render_order(order, actor))  # starter
    CompanySettings.objects.update_or_create(pk=1, defaults={"name": "Жишээ ХХК"})
    upload(OrderType.HIRED, docx_with("Манай загвар: {{ company_name }}"))
    assert "Манай загвар: Жишээ ХХК" in text_of(order_docs.render_order(order, actor))
    OrderTemplate.objects.filter(order_type=OrderType.HIRED).update(file="")  # cleared: the starter again
    assert "ТУШААЛ" in text_of(order_docs.render_order(order, actor))


def test_a_missing_uploaded_file_is_an_error_not_a_silent_fallback(hired: Employee, actor: User) -> None:
    upload(OrderType.HIRED, docx_with("{{ company_name }}"))
    OrderTemplate.objects.get(order_type=OrderType.HIRED).file.delete(save=False)
    with pytest.raises(order_docs.OrderDocError):
        order_docs.render_order(hire_order(hired), actor)


def test_letterhead_on_is_true_without_a_row_or_file() -> None:
    assert OrderTemplate.letterhead_on(OrderType.HIRED) is True  # no row yet
    OrderTemplate.objects.create(order_type=OrderType.HIRED, show_letterhead=False)
    assert OrderTemplate.letterhead_on(OrderType.HIRED) is True  # no file: the starter, which always has it


def test_letterhead_new_row_defaults_to_on() -> None:
    row = OrderTemplate.objects.create(order_type=OrderType.POSITION)
    assert row.show_letterhead is True


def test_letterhead_migration_data_step_turns_off_rows_with_a_file() -> None:
    from django.apps import apps

    migration = importlib.import_module("employees.migrations.0036_ordertemplate_show_letterhead")
    upload(OrderType.HIRED, docx_with("Манай загвар"))
    OrderTemplate.objects.get_or_create(order_type=OrderType.DEPARTMENT)
    OrderTemplate.objects.update(show_letterhead=True)
    migration.turn_off_for_uploaded(apps, None)
    assert OrderTemplate.objects.get(order_type=OrderType.HIRED).show_letterhead is False
    assert OrderTemplate.objects.get(order_type=OrderType.DEPARTMENT).show_letterhead is True


def test_letterhead_on_reads_the_flag_for_an_uploaded_file() -> None:
    upload(OrderType.DEPARTMENT, docx_with("Манай загвар"))
    assert OrderTemplate.letterhead_on(OrderType.DEPARTMENT) is True
    OrderTemplate.objects.filter(order_type=OrderType.DEPARTMENT).update(show_letterhead=False)
    assert OrderTemplate.letterhead_on(OrderType.DEPARTMENT) is False
