"""The load half of the checklist template service: list_templates and load_template. Rights come from the
ChecklistTemplate ModelAdmin (the manage_checklists right); the form choices come from checklists.forms."""

import pytest
from accounts.models import User
from checklists.forms import MANAGER_OWNER, owner_choices, template_match_choices
from checklists.models import ChecklistKind, ChecklistTemplate, ChecklistTemplateTask
from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.http import Http404
from django.test.utils import CaptureQueriesContext

from adminpanel.checklists import list_templates, load_template
from adminpanel.rights import NOT_FOUND_MESSAGE

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105


def _user(name: str, perm: bool = True, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_staff=staff)
    if perm:
        right = Permission.objects.get(content_type__app_label="checklists", codename="manage_checklists")
        user.user_permissions.add(right)
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture(autouse=True)
def _no_seeded_templates() -> None:
    """Migration checklists 0005 seeds a starter template; these tests count their own rows only."""
    ChecklistTemplate.objects.all().delete()


@pytest.fixture
def manager() -> User:
    return _user("checklist_load_manager")


def _task(template: ChecklistTemplate, position: int, title: str, group: Group | None = None) -> None:
    ChecklistTemplateTask.objects.create(
        template=template,
        position=position,
        title=title,
        group=group,
        manager=group is None,
        due_offset_days=0,
        required=True,
    )


def test_list_orders_by_kind_then_name_with_task_counts(manager: User) -> None:
    zebra = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Зебра")
    alpha = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Альфа")
    gone = ChecklistTemplate.objects.create(kind=ChecklistKind.OFFBOARDING, name="Гарах")
    _task(alpha, 0, "Нэг")
    _task(alpha, 1, "Хоёр")
    _task(gone, 0, "Гурав")

    out = list_templates(manager)

    assert [row["name"] for row in out["rows"]] == ["Гарах", "Альфа", "Зебра"]
    counts = {row["name"]: row["task_count"] for row in out["rows"]}
    assert counts == {"Гарах": 1, "Альфа": 2, "Зебра": 0}
    assert out["rows"][1]["kind"] == ChecklistKind.ONBOARDING
    assert out["rows"][1]["kind_label"] == str(ChecklistKind.ONBOARDING.label)
    assert out["can_add"] is True
    assert zebra.pk in {row["id"] for row in out["rows"]}


def test_list_filters_kind_and_active(manager: User) -> None:
    ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Идэвхтэй", active=True)
    ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Идэвхгүй", active=False)
    ChecklistTemplate.objects.create(kind=ChecklistKind.OFFBOARDING, name="Гарах идэвхтэй", active=True)

    by_kind = list_templates(manager, kind=ChecklistKind.ONBOARDING)
    assert {row["name"] for row in by_kind["rows"]} == {"Идэвхтэй", "Идэвхгүй"}

    by_active = list_templates(manager, active="0")
    assert [row["name"] for row in by_active["rows"]] == ["Идэвхгүй"]

    both = list_templates(manager, kind=ChecklistKind.ONBOARDING, active="1")
    assert [row["name"] for row in both["rows"]] == ["Идэвхтэй"]

    everything = list_templates(manager, active="")
    assert len(everything["rows"]) == 3


def test_load_returns_tasks_in_order_with_owner_strings(manager: User) -> None:
    group = Group.objects.create(name="Загварын эрхийн бүлэг")
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Ажилд орох")
    _task(template, 1, "Хоёр дахь", group=group)
    _task(template, 0, "Эхний")

    out = load_template(manager, template.pk)

    assert out["id"] == template.pk
    assert out["kind"] == ChecklistKind.ONBOARDING
    assert out["name"] == "Ажилд орох"
    assert out["active"] is True
    assert [task["title"] for task in out["tasks"]] == ["Эхний", "Хоёр дахь"]
    assert out["tasks"][0]["owner"] == MANAGER_OWNER
    assert out["tasks"][1]["owner"] == f"group:{group.pk}"
    assert out["tasks"][1]["id"] is not None
    assert out["owner_choices"] == owner_choices()
    assert out["can_change"] is True
    assert out["can_delete"] is True


def test_reason_choices_per_kind_match_template_match_choices(manager: User) -> None:
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.OFFBOARDING, name="Гарах загвар")

    out = load_template(manager, template.pk)

    assert out["reason_choices"] == {
        kind: template_match_choices(kind) for kind in (ChecklistKind.OFFBOARDING, ChecklistKind.ONBOARDING)
    }
    assert out["kinds"] == [(str(value), str(label)) for value, label in ChecklistKind.choices]


def test_add_form_defaults_and_can_add(manager: User) -> None:
    out = load_template(manager, None)

    assert out["id"] is None
    assert out["kind"] == ChecklistKind.values[0]
    assert out["name"] == ""
    assert out["is_default"] is False
    assert out["active"] is True
    assert out["reasons"] == []
    assert out["tasks"] == []
    assert out["can_change"] is True
    assert out["can_delete"] is False


def test_user_without_manage_checklists_404() -> None:
    outsider = _user("checklist_load_outsider", perm=False)
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Нууц загвар")

    with pytest.raises(Http404) as listed:
        list_templates(outsider)
    assert str(listed.value) == NOT_FOUND_MESSAGE

    with pytest.raises(Http404):
        load_template(outsider, template.pk)
    with pytest.raises(Http404):
        load_template(outsider, None)


def test_staff_with_right_can_change_true(manager: User) -> None:
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Эрхтэй")

    out = load_template(manager, template.pk)

    assert out["can_change"] is True


def test_load_query_count_fixed(manager: User) -> None:
    group = Group.objects.create(name="Тоолуурын эрхийн бүлэг")
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Олон даалгавар")
    for position in range(10):
        _task(template, position, f"Даалгавар {position}", group=group if position % 2 else None)

    with CaptureQueriesContext(connection) as queries:
        out = load_template(manager, template.pk)

    assert len(out["tasks"]) == 10
    assert len(queries.captured_queries) <= 8
