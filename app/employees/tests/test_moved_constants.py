"""The constants and the slot form moved out of view modules (P2 decoupling). The new homes expose the names the rest of the code uses."""

from employees import forms as employee_forms
from employees import views_apply, views_selfform, views_slots
from employees.services import apply_page
from employees.services import order_template_admin as admin_svc
from employees.staff_import import constants as staff_constants
from employees.staff_import import views as staff_views


def test_apply_page_token_limits_live_in_the_service() -> None:
    assert apply_page.UNKNOWN_TOKEN_LIMIT == 20
    assert apply_page.UNKNOWN_TOKEN_WINDOW == 600
    assert views_apply.UNKNOWN_TOKEN_LIMIT is apply_page.UNKNOWN_TOKEN_LIMIT
    assert views_apply.UNKNOWN_TOKEN_WINDOW is apply_page.UNKNOWN_TOKEN_WINDOW


def test_selfform_messages_live_in_their_own_module() -> None:
    from employees.selfform import messages

    assert messages.NOTE_NEEDED == "Засах шалтгаанаа бичнэ үү."
    assert messages.REASON_NEEDED == "Татгалзсан шалтгаанаа бичнэ үү."
    assert views_selfform._NOTE_NEEDED is messages.NOTE_NEEDED
    assert views_selfform._REASON_NEEDED is messages.REASON_NEEDED


def test_staff_import_constants_live_in_their_own_module() -> None:
    assert staff_constants.REJECTED_NAME == "алдаатай-мөрүүд.xlsx"
    assert staff_views.REJECTED_NAME is staff_constants.REJECTED_NAME
    assert staff_views.PREVIEW_ERRORS is staff_constants.PREVIEW_ERRORS
    assert staff_views.STATUS_LOOK is staff_constants.STATUS_LOOK
    assert set(staff_constants.PREVIEW_ERRORS) == {"count", "none", "claimed", "file", "busy"}
    assert set(staff_constants.STATUS_LOOK) == {"new", "duplicate", "error"}


def test_order_template_messages_live_in_the_service() -> None:
    assert admin_svc.BAD_REQUEST_MESSAGE == "Хүсэлтийн өгөгдөл буруу байна."
    assert admin_svc.BAD_UPDATED_AT_MESSAGE == "«updated_at» талбар дутуу эсвэл буруу байна."
    assert admin_svc.BAD_LETTERHEAD_MESSAGE == "«Бланк дээр гаргах» сонголт үнэн эсвэл худал байх ёстой."
    assert admin_svc.BAD_EMPLOYEE_MESSAGE == "«employee_id» талбар буруу байна."


def test_slot_form_lives_in_employees_forms() -> None:
    assert hasattr(employee_forms, "SlotForm")
    assert views_slots.SlotForm is employee_forms.SlotForm
