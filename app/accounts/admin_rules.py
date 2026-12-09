"""User and role rules shared by the admin panel's services (adminpanel) and the assistant.

The rules were moved here from the Django admin module (accounts/admin.py, deleted in P4). Kept apart from the admin
forms on purpose: the services import these rules without any form module. Bodies are unchanged; only card_rank and
log_reset lost their underscore.
"""

from typing import Any

from django.apps import apps
from django.contrib.auth.models import Permission
from django.utils.translation import gettext as _

from .models import User

# Apps whose permissions never appear in the role editor (Django internals).
HIDDEN_PERMISSION_APPS = ("admin", "auth", "contenttypes", "sessions")


def _card_app_label(permission: Permission) -> str:
    # The employee switches sit on the production table model (macs.Employee), so they show under Ажилтан.
    app_label = permission.content_type.app_label
    return {"macs": "employees"}.get(app_label, app_label)


# The order of the module cards after the Switches card. Fixed here, because the database's content type ids
# (which the permission rows arrive in) differ between databases: the Firebird template orders them otherwise.
CARD_ORDER = ("accounts", "employees", "checklists", "leave", "lists", "recruitment", "reports")


def permission_group(permission: Permission) -> str:
    """Card title: one card per module (app). The accounts app holds the cross-module switches."""
    app_label = _card_app_label(permission)
    if app_label == "accounts":
        return _("Switches")
    return str(apps.get_app_config(app_label).verbose_name)


def card_rank(permission: Permission) -> int:
    app_label = _card_app_label(permission)
    return CARD_ORDER.index(app_label) if app_label in CARD_ORDER else len(CARD_ORDER)


def is_default_permission(permission: Permission) -> bool:
    """Django's own add/change/delete/view_<model>; custom switches like view_salary are not."""
    model_class = permission.content_type.model_class()
    action, _sep, model = permission.codename.partition("_")
    return (
        model_class is not None
        and action in model_class._meta.default_permissions
        and model == model_class._meta.model_name
    )


def permission_label(permission: Permission) -> str:
    """Translated label. Django stores default names ("Can add user") in English; those show
    just the verb, because the card title already names the model."""
    if is_default_permission(permission):
        verbs = {"add": _("Add"), "change": _("Change"), "delete": _("Delete"), "view": _("View")}
        return verbs[permission.codename.partition("_")[0]]
    return permission.name


# One line per permission: what ticking it lets a person do (the role form shows it under the label, 2026-12-03).
# Keyed "<app>.<codename>". First drafts in Mongolian: they need a native-speaker read (COWORK Inbox). A permission
# with no line shows no help text, so a new permission works before its line is written.
PERMISSION_HELP: dict[str, str] = {
    "accounts.approve_leave": "Ажилтны чөлөөний хүсэлтийг батлах эсвэл татгалзах.",
    "accounts.issue_orders": "Хүний нөөцийн тушаал гаргах, баталгаажуулах.",
    "accounts.export_lists": "Жагсаалт, тайланг Excel файл болгон татах.",
    "accounts.view_audit": "Хэн, хэзээ, юуг өөрчилснийг харуулсан аудитыг үзэх.",
    "accounts.sign_orders": "Тушаалд дэлгэц дээр гарын үсэг зурах.",
    "accounts.attach_order_files": "Тушаалд скан эсвэл файл хавсаргах.",
    "macs.view_employees": "Бүх ажилтны жагсаалт, үндсэн мэдээллийг харах. Үгүй бол зөвхөн өөрийнхөө мэдээллийг харна.",
    "macs.manage_employees": "Ажилтан нэмэх, мэдээллийг нь засах, ажилд авах, чөлөөлөх.",
    "macs.view_personal": "Регистрийн дугаар, төрсөн огноо, утас, хаяг, гэр бүлийн мэдээллийг харах.",
    "macs.view_salary": "Цалин, нийгмийн даатгал, банкны мэдээллийг харах.",
    "macs.manage_salary": "Цалин, даатгалын мэдээллийг засах.",
    "checklists.manage_checklists": "Ажилд авах, ажлаас гарах жагсаалтын загварыг засах.",
    "checklists.override_offboarding": "Даалгавар дуусаагүй байхад ажилтныг ажлаас гаргах.",
    "employees.manage_position_slots": "Албан тушаал бүрийн орон тооны төлөвлөгөөг засах.",
    "employees.override_position_slots": "Орон тоо дүүрсэн албан тушаалд ч ажилтан авахыг зөвшөөрөх.",
    "leave.view_leave": "Бүх ажилтны чөлөө, амралтын үлдэгдэл болон түүхийг харах.",
    "leave.record_leave": "Ажилтны өмнөөс чөлөө, амралт бүртгэх.",
    "leave.manage_leave_settings": "Чөлөөний төрөл, амралтын хуулийн тохиргоо, баярын өдрийг засах.",
    "leave.request_own_leave": "Өөрийнхөө чөлөөний хүсэлтийг илгээх.",
    "lists.manage_lists": "Сонгох жагсаалтын утгыг нэмэх, засах.",
    "recruitment.manage_recruitment": "Ажлын байр, горилогчдыг удирдах.",
    "reports.view_reports": "Тайлан нээж харах.",
    "reports.manage_saved_views": "Бусдын хадгалсан харагдацыг засах, устгах.",
    "assistant.use_assistant": "Туслахын ажлын талбарыг ашиглаж, өгөгдлөөс хүснэгт гаргах.",
    "assistant.manage_saved_tables": "Бусдын хадгалсан хүснэгтийг устгах.",
}


def permission_help(permission: Permission) -> str:
    """The one-line description of a permission, or "" when none is written."""
    return PERMISSION_HELP.get(f"{permission.content_type.app_label}.{permission.codename}", "")


def permission_queryset() -> Any:
    """Business-action permissions only (COWORK T-002): Django's default add/change/delete/view
    per model and internal apps are hidden, and so are leftovers of a removed app or model (payroll, D-038),
    whose rows stay in the database but have no card to go in."""
    candidates = Permission.objects.exclude(content_type__app_label__in=HIDDEN_PERMISSION_APPS).select_related(
        "content_type"
    )
    keep = [p.pk for p in candidates if p.content_type.model_class() is not None and not is_default_permission(p)]
    return Permission.objects.filter(pk__in=keep).select_related("content_type").order_by("content_type", "id")


LAST_ADMIN_MESSAGE = "Сүүлийн супер админы эрхийг хасах боломжгүй: дор хаяж нэг идэвхтэй супер админ үлдэнэ."


def _admins() -> Any:
    """Users who can still run the back office: active, admin console access and every permission."""
    return User.objects.filter(is_active=True, is_staff=True, is_superuser=True)


def is_last_admin(user: User) -> bool:
    return user.pk is not None and not _admins().exclude(pk=user.pk).exists() and _admins().filter(pk=user.pk).exists()


def log_reset(user: User, by: User) -> None:
    from employees.models import ActivityEntry, ActivityKind, Employee

    employee = Employee.objects.filter(ext__user=user).first()
    if employee is not None:
        ActivityEntry.objects.create(employee=employee, by=by, kind=ActivityKind.CHANGED, message="Нууц үг шинэчилсэн")
