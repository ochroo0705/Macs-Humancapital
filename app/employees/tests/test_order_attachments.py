from datetime import date
from pathlib import Path

import pytest
from accounts.models import User
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404

from employees import access
from employees.models import (
    ActivityEntry,
    Employee,
    Event,
    HrOrder,
    OrderAttachment,
    OrderSigning,
    OrderState,
    OrderType,
)
from employees.services import order_popups, order_signing, orders
from employees.services.orders import OrderError
from employees.tests.test_order_docs import _need_pdf_font
from employees.tests.test_order_signing import _grant, _png, _registered_transfer, _stored_files

pytestmark = pytest.mark.django_db


def make_order(employee: Employee) -> HrOrder:
    return HrOrder.objects.create(
        employee=employee,
        is_hire=True,
        order_type=OrderType.HIRED,
        number="Т/9001",
        date=date(2026, 1, 5),
    )


def test_attachment_belongs_to_order_and_orders_by_time(hired: Employee, actor) -> None:
    order = make_order(hired)
    first = OrderAttachment.objects.create(
        order=order,
        file=SimpleUploadedFile("first.pdf", b"%PDF-1.4 first", content_type="application/pdf"),
        original_name="first.pdf",
        uploaded_by=actor,
    )
    second = OrderAttachment.objects.create(
        order=order,
        file=SimpleUploadedFile("second.pdf", b"%PDF-1.4 second", content_type="application/pdf"),
        original_name="second.pdf",
        uploaded_by=actor,
    )
    assert list(order.attachments.all()) == [first, second]


# --- attaching and removing files (Task 3a) -------------------------------------------------------------------


def _upload(name: str = "annex.pdf") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, b"%PDF-1.4 annex", content_type="application/pdf")


def _sign(order: HrOrder, user: User) -> HrOrder:
    return order_signing.sign_order(order, by=user, png=_png(), method=OrderSigning.Method.DRAWN)


def test_can_attach_order_files_needs_switch_and_manage(actor: User) -> None:
    assert not access.can_attach_order_files(User.objects.get(pk=actor.pk))
    _grant(actor, "attach_order_files")
    assert not access.can_attach_order_files(User.objects.get(pk=actor.pk))  # no manage_employees yet
    _grant(actor, "manage_employees", app_label="macs")
    assert access.can_attach_order_files(User.objects.get(pk=actor.pk))


def test_attach_to_registered_order_keeps_state(actor: User, hired: Employee) -> None:
    order = _registered_transfer(hired, actor)
    event = Event.objects.get(pk=order.event_id)
    assert event.applied_at is None
    attachment = orders.add_attachment(order, _upload(), by=actor)
    order.refresh_from_db()
    event.refresh_from_db()
    assert order.state == OrderState.REGISTERED
    assert event.applied_at is None  # no apply_waiting
    assert order.attachments.count() == 1
    assert attachment.original_name == "annex.pdf"
    assert attachment.uploaded_by == actor


@pytest.mark.parametrize("attach_first", [True, False])
def test_attach_then_sign_and_sign_then_attach(actor: User, hired: Employee, attach_first: bool) -> None:
    _need_pdf_font()
    _grant(actor, "sign_orders")
    order = _registered_transfer(hired, actor)
    if attach_first:
        orders.add_attachment(order, _upload(), by=actor)
        order = _sign(order, actor)
    else:
        order = _sign(order, actor)
        orders.add_attachment(order, _upload(), by=actor)
    order.refresh_from_db()
    assert order.state == OrderState.SIGNED
    assert order.attachments.count() == 1
    assert order.file.name.endswith("-signed.pdf")


def test_attach_to_signed_order_works_state_stays_signed(actor: User, hired: Employee) -> None:
    _need_pdf_font()
    _grant(actor, "sign_orders")
    order = _sign(_registered_transfer(hired, actor), actor)
    orders.add_attachment(order, _upload(), by=actor)
    order.refresh_from_db()
    assert order.state == OrderState.SIGNED
    assert order.attachments.count() == 1


def test_attach_to_cancelled_order_refused(actor: User, hired: Employee) -> None:
    order = _registered_transfer(hired, actor)
    HrOrder.objects.filter(pk=order.pk).update(state=OrderState.CANCELLED)
    order.refresh_from_db()
    files_before = _stored_files()
    with pytest.raises(OrderError) as info:
        orders.add_attachment(order, _upload(), by=actor)
    assert info.value.errors == {"__all__": "Цуцалсан тушаалд файл хавсаргах боломжгүй."}
    assert order.attachments.count() == 0
    assert _stored_files() == files_before  # nothing written to storage


def test_remove_foreign_attachment_refused(actor: User, hired: Employee) -> None:
    order_a = _registered_transfer(hired, actor)
    order_b = make_order(hired)
    attachment_b = orders.add_attachment(order_b, _upload("b.pdf"), by=actor)
    with pytest.raises(OrderError) as info:
        orders.remove_attachment(order_a, attachment_b, by=actor)
    assert info.value.errors == {"__all__": "Хавсралт олдсонгүй."}
    assert OrderAttachment.objects.filter(pk=attachment_b.pk).exists()


def test_remove_attachment_deletes_file_and_logs(
    actor: User, hired: Employee, django_capture_on_commit_callbacks
) -> None:
    order = _registered_transfer(hired, actor)
    attachment = orders.add_attachment(order, _upload(), by=actor)
    path = attachment.file.path
    name = attachment.original_name
    with django_capture_on_commit_callbacks(execute=True):
        orders.remove_attachment(order, attachment, by=actor)
    assert order.attachments.count() == 0
    assert not Path(path).exists()
    entry = ActivityEntry.objects.get(order=order, message__contains="хавсралт устгасан")
    assert name in entry.message


def test_signing_unaffected_by_missing_attach_switch(actor: User, hired: Employee) -> None:
    _need_pdf_font()
    _grant(actor, "sign_orders")
    assert not access.can_attach_order_files(actor)
    order = _registered_transfer(hired, actor)
    signed = _sign(order, actor)
    assert signed.state == OrderState.SIGNED


# --- the upload pop-up: several files, its own switch (Task 3b) -----------------------------------------------


def _grant_attach(actor: User) -> User:
    _grant(actor, "manage_employees", app_label="macs")
    _grant(actor, "attach_order_files")
    return User.objects.get(pk=actor.pk)  # fresh permission cache


def test_upload_popup_requires_attach_switch(actor: User, hired: Employee) -> None:
    _grant(actor, "manage_employees", app_label="macs")  # HR staff, but no attach switch
    user = User.objects.get(pk=actor.pk)
    order = _registered_transfer(hired, actor)
    with pytest.raises(PermissionDenied):
        order_popups.upload_popup(user, order)
    with pytest.raises(PermissionDenied):
        order_popups.submit_upload(user, order, [_upload()])
    _grant(actor, "attach_order_files")
    user = User.objects.get(pk=actor.pk)
    assert order_popups.upload_popup(user, order).title == "Файл хавсаргах"


def test_upload_popup_cancelled_order_is_404(actor: User, hired: Employee) -> None:
    user = _grant_attach(actor)
    order = _registered_transfer(hired, actor)
    HrOrder.objects.filter(pk=order.pk).update(state=OrderState.CANCELLED)
    order.refresh_from_db()
    with pytest.raises(Http404):
        order_popups.upload_popup(user, order)
    with pytest.raises(Http404):
        order_popups.submit_upload(user, order, [_upload()])


def test_submit_upload_several_files_all_or_nothing(actor: User, hired: Employee) -> None:
    user = _grant_attach(actor)
    order = _registered_transfer(hired, actor)
    ok, _popup = order_popups.submit_upload(user, order, [_upload("a.pdf"), _upload("b.pdf")])
    assert ok is True
    assert order.attachments.count() == 2
    order.refresh_from_db()
    assert order.state == OrderState.REGISTERED  # attaching never signs

    other = make_order(hired)
    bad_text = SimpleUploadedFile("note.pdf", b"hello text", content_type="application/pdf")
    ok, popup = order_popups.submit_upload(user, other, [_upload("c.pdf"), bad_text])
    assert ok is False
    assert "files" in popup.form.errors
    assert other.attachments.count() == 0  # the good file was not attached either


def test_submit_upload_empty_list_is_form_error(actor: User, hired: Employee) -> None:
    user = _grant_attach(actor)
    order = _registered_transfer(hired, actor)
    ok, popup = order_popups.submit_upload(user, order, [])
    assert ok is False and "files" in popup.form.errors
    assert order.attachments.count() == 0


def test_submit_upload_second_file_fails_leaves_nothing(
    actor: User, hired: Employee, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _grant_attach(actor)
    order = _registered_transfer(hired, actor)
    real_add = orders.add_attachment
    calls: list[str] = []

    def second_fails(order_arg: HrOrder, upload: SimpleUploadedFile, *, by: User) -> OrderAttachment:
        calls.append(upload.name)
        if len(calls) == 2:
            raise OrderError({"__all__": "Хоёр дахь файл алдаатай."})
        return real_add(order_arg, upload, by=by)

    monkeypatch.setattr(order_popups.orders, "add_attachment", second_fails)
    files_before = _stored_files()
    ok, popup = order_popups.submit_upload(user, order, [_upload("a.pdf"), _upload("b.pdf")])
    assert ok is False
    assert popup.form.non_field_errors() == ["Хоёр дахь файл алдаатай."]
    assert OrderAttachment.objects.filter(order=order).count() == 0
    assert _stored_files() == files_before  # the first file's stored copy was removed too


# --- the activity log does not name a file on a hire or rehire order (fix wave) ---------------------------------


def test_hire_order_attach_log_hides_file_name(actor: User, hired: Employee) -> None:
    order = make_order(hired)
    orders.add_attachment(order, _upload("salary-scan.pdf"), by=actor)
    entry = ActivityEntry.objects.get(order=order, message__contains="файл хавсаргасан")
    assert "salary-scan.pdf" not in entry.message


def test_hire_order_remove_log_hides_file_name(
    actor: User, hired: Employee, django_capture_on_commit_callbacks
) -> None:
    order = make_order(hired)
    attachment = orders.add_attachment(order, _upload("salary-scan.pdf"), by=actor)
    with django_capture_on_commit_callbacks(execute=True):
        orders.remove_attachment(order, attachment, by=actor)
    entry = ActivityEntry.objects.get(order=order, message__contains="хавсралт устгасан")
    assert "salary-scan.pdf" not in entry.message


def test_transfer_order_attach_log_shows_file_name(actor: User, hired: Employee) -> None:
    order = _registered_transfer(hired, actor)
    orders.add_attachment(order, _upload("annex-name.pdf"), by=actor)
    entry = ActivityEntry.objects.get(order=order, message__contains="файл хавсаргасан")
    assert "annex-name.pdf" in entry.message
