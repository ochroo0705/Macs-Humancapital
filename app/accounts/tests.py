
import pytest
from django.contrib.auth.models import Group

from accounts.models import User
from accounts.roles import ACCOUNTANT, ADMIN, AUDITOR, DEFAULT_SWITCHES, EMPLOYEE, HR, ROLE_LABELS


@pytest.mark.django_db
def test_role_groups_exist_with_default_switches() -> None:
    for name, codes_expected in DEFAULT_SWITCHES.items():
        group = Group.objects.get(name=name)
        codes = group.permissions.filter(content_type__app_label="accounts").values_list("codename", flat=True)
        assert set(codes) == set(codes_expected)


@pytest.mark.django_db
def test_new_user_gets_employee_role_only() -> None:
    user = User.objects.create_user("bat", password="x-long-pass-123")
    assert list(user.groups.values_list("name", flat=True)) == [EMPLOYEE]
    assert not user.has_perm("macs.view_salary")


@pytest.mark.django_db
def test_hr_cannot_see_salary_until_switched_on() -> None:
    user = User.objects.create_user("hr1", password="x-long-pass-123")
    user.groups.add(Group.objects.get(name=HR))
    assert user.has_perm("accounts.approve_leave")
    assert not User.objects.get(pk=user.pk).has_perm("macs.view_salary")


@pytest.mark.django_db
def test_sign_orders_switch_default_roles() -> None:
    assert "sign_orders" in DEFAULT_SWITCHES[ADMIN]
    assert "sign_orders" not in DEFAULT_SWITCHES[HR]
    admin = User.objects.create_user("adm-sign", password="x-long-pass-123")
    admin.groups.add(Group.objects.get(name=ADMIN))
    assert User.objects.get(pk=admin.pk).has_perm("accounts.sign_orders")
    hr = User.objects.create_user("hr-sign", password="x-long-pass-123")
    hr.groups.add(Group.objects.get(name=HR))
    assert not User.objects.get(pk=hr.pk).has_perm("accounts.sign_orders")


@pytest.mark.django_db
def test_attach_order_files_switch_default_roles() -> None:
    assert "attach_order_files" in DEFAULT_SWITCHES[ADMIN]
    assert "attach_order_files" in DEFAULT_SWITCHES[HR]
    for role in (ACCOUNTANT, EMPLOYEE, AUDITOR):
        assert "attach_order_files" not in DEFAULT_SWITCHES[role]
    admin = User.objects.create_user("adm-attach", password="x-long-pass-123")
    admin.groups.add(Group.objects.get(name=ADMIN))
    assert User.objects.get(pk=admin.pk).has_perm("accounts.attach_order_files")
    hr = User.objects.create_user("hr-attach", password="x-long-pass-123")
    hr.groups.add(Group.objects.get(name=HR))
    assert User.objects.get(pk=hr.pk).has_perm("accounts.attach_order_files")


@pytest.mark.django_db
def test_permission_labels_are_mongolian() -> None:
    from django.contrib.auth.models import Permission
    from django.utils import translation

    from accounts.admin_rules import permission_label

    with translation.override("mn"):
        add_user = permission_label(Permission.objects.get(codename="add_user"))
        approve = permission_label(Permission.objects.get(codename="approve_leave"))
    assert add_user == "Нэмэх"
    assert approve == "Чөлөө, амралт батлах"


@pytest.mark.django_db
def test_role_editor_skips_permissions_of_removed_apps() -> None:
    """A removed app (payroll, D-038) leaves its permission rows behind; the role editor must not crash on them."""
    from django.contrib.auth.models import Permission
    from django.contrib.contenttypes.models import ContentType

    from accounts.admin_rules import permission_queryset

    gone = ContentType.objects.create(app_label="payroll", model="payrollrule")
    stale = Permission.objects.create(content_type=gone, codename="manage_payroll_settings", name="Цалингийн тохиргоо")
    assert stale not in permission_queryset()


def test_full_name_is_family_name_first() -> None:
    assert User(first_name="Сарантуяа", last_name="Ганбатын").get_full_name() == "Ганбатын Сарантуяа"
    assert User(first_name="Систем").get_full_name() == "Систем"


def test_role_labels_are_mongolian() -> None:
    assert ROLE_LABELS == {
        "Accountant": "Нягтлан",
        "Admin": "Админ",
        "Auditor": "Аудитор",
        "Employee": "Ажилтан",
        "HR": "Хүний нөөц",
    }

