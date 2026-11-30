"""The order pop-ups (edit the number, date and text; upload the signed scan; the history), without requests.

The views (`order_edit`, `order_upload`, `order_history`) and the JSON API both build these, so the rights, the states
and the Mongolian texts are written once here. A refusal is a result (`ok` False with the form errors), never a 4xx.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from accounts.models import User
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.http import Http404
from django.utils import timezone

from employees import access
from employees.forms import CancelEventForm, OrderFieldsForm, OrderUploadForm
from employees.models import Employee, HrOrder, OrderAttachment, OrderState
from employees.services import orders
from employees.services.orders import OrderError

EDIT_HINT = "Дугаарыг автоматаар санал болгосон, шаардлагатай бол өөрчилнө үү."
UPLOAD_TITLE = "Файл хавсаргах"
CANCEL_HINT = (
    "Тушаал «цуцалсан» болж түүхэнд үлдэнэ, дугаар нь хэвээр хадгалагдана. Ажилд авсан бүртгэл өөрөө хэвээр үлдэнэ."
)
CANCEL_LABEL = "Цуцлах"
EDITABLE_STATES = (OrderState.PENDING, OrderState.REGISTERED)


@dataclass
class OrderPopup:
    title: str
    hint: str
    form: OrderFieldsForm | OrderUploadForm | CancelEventForm
    order: HrOrder


def _require_manage(user: User) -> None:
    if not access.can_manage(user):
        raise PermissionDenied


def _check_editable(user: User, employee: Employee, order: HrOrder) -> None:
    _require_manage(user)
    if order.employee_id != employee.pk or order.state not in EDITABLE_STATES:
        raise Http404  # signed and cancelled orders are final; a foreign order is not found


def edit_popup(user: User, employee: Employee, order: HrOrder, values: Mapping[str, str] | None = None) -> OrderPopup:
    """The edit pop-up of an order. Unbound (`values` None) it shows the saved values, or a suggested number when the
    order has none; bound, it checks what was posted (the number and the date are required)."""
    _check_editable(user, employee, order)
    title = f"Тушаал: {order.get_order_type_display()}"
    if values is not None:
        return OrderPopup(title, "", OrderFieldsForm(values, required=True, date_required=True), order)
    suggested = "" if order.number else orders.suggest_number(date.today())
    form = OrderFieldsForm(
        required=True,
        date_required=True,
        initial={
            "number": order.number or suggested,
            "date": order.date,
            "summary": order.summary,
            "issued_by": order.issued_by,
        },
    )
    return OrderPopup(title, EDIT_HINT if suggested else "", form, order)


def submit_edit(
    user: User, employee: Employee, order: HrOrder, values: Mapping[str, str]
) -> tuple[bool, OrderPopup, HrOrder | None]:
    """Check and save the edit. Returns (ok, popup, the registered order or None). A service refusal goes onto the
    form's fields (`number`, `date`, `__all__`...), and nothing is written."""
    popup = edit_popup(user, employee, order, values)
    form = popup.form
    if not isinstance(form, OrderFieldsForm) or not form.is_valid():
        return False, popup, None
    data = form.cleaned_data
    try:
        done = orders.register(
            order,
            number=data["number"],
            date=data["date"],
            summary=data["summary"],
            issued_by=data["issued_by"],
            by=user,
        )
    except OrderError as error:
        form.add_service_errors(error.errors)
        return False, popup, None
    return True, popup, done


def _check_attach(user: User, order: HrOrder) -> None:
    # the attach switch (separate from signing); a cancelled order takes no files and is not found
    if not access.can_attach_order_files(user):
        raise PermissionDenied
    if order.state == OrderState.CANCELLED:
        raise Http404


def upload_popup(user: User, order: HrOrder) -> OrderPopup:
    _check_attach(user, order)
    return OrderPopup(UPLOAD_TITLE, "", OrderUploadForm(), order)


def delete_attachment(user: User, order: HrOrder, attachment: OrderAttachment) -> list[str]:
    """Remove one extra file of the order (the attach switch and the manage right; a cancelled order is 404). Returns
    the messages of a refusal, [] when the file is removed. The order's state does not change."""
    _check_attach(user, order)
    try:
        orders.remove_attachment(order, attachment, by=user)
    except OrderError as error:
        return list(error.errors.values())
    return []


def submit_upload(user: User, order: HrOrder, files: list[UploadedFile]) -> tuple[bool, OrderPopup]:
    """Attach one or more files to the order. All or nothing: every file is checked first, then each is attached in
    one transaction. A file the form refuses (or no file at all), or a service refusal, stays on the pop-up as a
    message and nothing is attached. Attaching never changes the order's state."""
    _check_attach(user, order)
    form = OrderUploadForm({}, {"files": list(files)})
    popup = OrderPopup(UPLOAD_TITLE, "", form, order)
    if not form.is_valid():
        return False, popup
    created: list[OrderAttachment] = []
    try:
        with transaction.atomic():
            for upload in form.cleaned_data["files"]:
                created.append(orders.add_attachment(order, upload, by=user))
    except BaseException as error:
        # the rows roll back with the transaction; the files already written must go too (storage is not transactional)
        for attachment in created:
            attachment.file.storage.delete(attachment.file.name)
        if not isinstance(error, OrderError):
            raise
        for message in error.errors.values():
            form.add_error(None, message)
        return False, popup
    return True, popup


def _check_cancellable(user: User, employee: Employee, order: HrOrder) -> None:
    _require_manage(user)
    # pending: never issued; signed or cancelled: final; a change's order goes with its change
    if order.employee_id != employee.pk or order.state != OrderState.REGISTERED or order.event_id is not None:
        raise Http404


def cancel_popup(user: User, employee: Employee, order: HrOrder, data: Mapping[str, str] | None = None) -> OrderPopup:
    """The cancel pop-up of a registered order with no change behind it (the hire order). Unbound it asks for the
    reason; bound (`data` given) it checks the posted reason."""
    _check_cancellable(user, employee, order)
    title = f"Тушаал цуцлах: {order.get_order_type_display()} № {order.number}"
    form = CancelEventForm(data) if data is not None else CancelEventForm()
    return OrderPopup(title, CANCEL_HINT, form, order)


def submit_cancel(user: User, employee: Employee, order: HrOrder, data: Mapping[str, str]) -> tuple[bool, OrderPopup]:
    """Check the reason and cancel the order. Returns (ok, popup). A missing reason goes onto the `reason` field, a
    service refusal onto the form as a general message, and nothing is written."""
    popup = cancel_popup(user, employee, order, data)
    form = popup.form
    if not isinstance(form, CancelEventForm) or not form.is_valid():
        return False, popup
    try:
        orders.cancel_order(order, reason=form.cleaned_data["reason"], by=user)
    except OrderError as error:
        form.add_error(None, "; ".join(error.errors.values()))
        return False, popup
    return True, popup


def history_title(order: HrOrder) -> str:
    number = f" · № {order.number}" if order.number else ""
    return f"Тушаалын түүх: {order.get_order_type_display()}{number}"


def history_entries(order: HrOrder) -> list[dict[str, Any]]:
    """The order's activity, newest first: who (a name, the username, or «Систем»), when, what and the changes."""
    rows = order.activity.select_related("by").order_by("-at", "-id")
    return [
        {
            "by": _who(entry.by),
            "at": timezone.localtime(entry.at).strftime("%Y-%m-%d %H:%M"),
            "message": entry.message,
            "changes": entry.changes,
        }
        for entry in rows
    ]


def _who(user: User | None) -> str:
    if user is None:
        return "Систем"
    return user.get_full_name() or user.username
