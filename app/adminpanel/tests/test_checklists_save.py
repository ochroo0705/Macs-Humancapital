"""The save and delete half of the checklist template service: save_template and delete_template. Rights come from the
ChecklistTemplate ModelAdmin (the manage_checklists right); a refused save writes nothing; a saved change writes one
AdminAction row for the saving user."""

from datetime import date
from typing import Any

import pytest
from accounts.models import User
from checklists.forms import MANAGER_OWNER
from checklists.models import Checklist, ChecklistKind, ChecklistTemplate, ChecklistTemplateTask
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.http import Http404
from macs.models import Employee, FiredReason

import adminpanel.checklists as checklists_service
from adminpanel import audit
from adminpanel.checklists import delete_template, save_template
from adminpanel.models import ADDITION, CHANGE, DELETION, AdminAction

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
DUPLICATE_DEFAULT_MESSAGE = "Энэ төрөлд үндсэн загвар аль хэдийн байна."
OTHER_KIND_MESSAGE = "Сонгосон утга энэ төрлийн загварт тохирохгүй байна."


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
    return _user("checklist_save_manager")


@pytest.fixture
def group() -> Group:
    return Group.objects.create(name="Хадгалах эрхийн бүлэг")


def _row(
    title: str = "Даалгавар",
    owner: str = MANAGER_OWNER,
    due: int | str = 0,
    required: bool = True,
    id: int | None = None,
) -> dict[str, Any]:
    return {"id": id, "title": title, "owner": owner, "due_offset_days": due, "required": required}


def _values(
    kind: str = ChecklistKind.ONBOARDING,
    name: str = "Загвар",
    tasks: list[dict[str, Any]] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    values: dict[str, Any] = {
        "kind": kind,
        "name": name,
        "is_default": False,
        "active": True,
        "reasons": [],
        "tasks": tasks if tasks is not None else [],
    }
    values.update(extra)
    return values


def _task(template: ChecklistTemplate, position: int, title: str, group: Group | None = None) -> ChecklistTemplateTask:
    return ChecklistTemplateTask.objects.create(
        template=template,
        position=position,
        title=title,
        group=group,
        manager=group is None,
        due_offset_days=0,
        required=True,
    )


def _messages(out: Any) -> list[str]:
    messages = list(out["form_errors"])
    for errors in out["field_errors"].values():
        messages.extend(errors)
    return messages


def _counts() -> tuple[int, int, int]:
    template_type = ContentType.objects.get_for_model(ChecklistTemplate)
    return (
        ChecklistTemplate.objects.count(),
        ChecklistTemplateTask.objects.count(),
        AdminAction.objects.filter(content_type=template_type).count(),
    )


def test_add_template_with_two_tasks_stores_positions_0_1(manager: User, group: Group) -> None:
    out = save_template(
        manager,
        None,
        _values(tasks=[_row("Нэг"), _row("Хоёр", owner=f"group:{group.pk}", due=-2, required=False)]),
    )

    assert out == {"ok": True, "id": out["id"], "form_errors": [], "field_errors": {}}
    template = ChecklistTemplate.objects.get(pk=out["id"])
    tasks = list(template.tasks.order_by("position"))
    assert [(task.position, task.title) for task in tasks] == [(0, "Нэг"), (1, "Хоёр")]
    assert tasks[0].manager is True and tasks[0].group is None
    assert tasks[1].manager is False and tasks[1].group_id == group.pk
    assert tasks[1].due_offset_days == -2
    assert tasks[1].required is False


def test_edit_replaces_removed_task_and_keeps_kept_task_id(manager: User) -> None:
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Засах")
    kept = _task(template, 0, "Үлдэх")
    removed = _task(template, 1, "Устах")

    out = save_template(
        manager,
        template.pk,
        _values(name="Засах", tasks=[_row("Үлдэх", id=kept.pk), _row("Шинэ")]),
    )

    assert out["ok"] is True
    remaining = list(template.tasks.order_by("position"))
    added = template.tasks.exclude(pk=kept.pk).get()
    assert added.title == "Шинэ"
    assert [(task.pk, task.title, task.position) for task in remaining] == [
        (kept.pk, "Үлдэх", 0),
        (added.pk, "Шинэ", 1),
    ]
    assert not ChecklistTemplateTask.objects.filter(pk=removed.pk).exists()


def test_audit_failure_rolls_back_everything(manager: User, monkeypatch: pytest.MonkeyPatch) -> None:
    """The AdminAction write fails after the name changed, a task was removed and a task was added: the atomic block
    must undo all three, so the database reads exactly as before."""
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Анхны нэр")
    kept = _task(template, 0, "Үлдэх")
    _task(template, 1, "Устах")
    tasks_before = sorted(
        ChecklistTemplateTask.objects.filter(template=template).values_list("pk", "title", "position")
    )
    counts_before = _counts()

    def audit_fails(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("audit failure")

    monkeypatch.setattr(audit, "log_action", audit_fails)
    with pytest.raises(RuntimeError, match="audit failure"):
        save_template(
            manager,
            template.pk,
            _values(name="Шинэ нэр", tasks=[_row("Үлдэх", id=kept.pk), _row("Нэмэгдсэн")]),
        )

    assert ChecklistTemplate.objects.get(pk=template.pk).name == "Анхны нэр"
    tasks_after = sorted(ChecklistTemplateTask.objects.filter(template=template).values_list("pk", "title", "position"))
    assert tasks_after == tasks_before
    assert _counts() == counts_before


def test_reorder_rows_changes_positions(manager: User) -> None:
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Дараалал")
    first = _task(template, 0, "А")
    second = _task(template, 1, "Б")

    out = save_template(
        manager,
        template.pk,
        _values(name="Дараалал", tasks=[_row("Б", id=second.pk), _row("А", id=first.pk)]),
    )

    assert out["ok"] is True
    first.refresh_from_db()
    second.refresh_from_db()
    assert (second.position, first.position) == (0, 1)


def test_foreign_task_id_is_not_adopted(manager: User) -> None:
    other = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Бусад загвар")
    foreign = _task(other, 0, "Бусдын даалгавар")
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Өөрийн загвар")

    out = save_template(
        manager,
        template.pk,
        _values(name="Өөрийн загвар", tasks=[_row("Шинэ мөр", id=foreign.pk)]),
    )

    assert out["ok"] is True
    foreign.refresh_from_db()
    assert foreign.template_id == other.pk
    assert foreign.title == "Бусдын даалгавар"
    adopted = template.tasks.get()
    assert adopted.pk != foreign.pk
    assert adopted.title == "Шинэ мөр"


def test_missing_owner_refused_names_row(manager: User) -> None:
    before = _counts()

    out = save_template(manager, None, _values(tasks=[_row("Эхний"), _row("Хоёр", owner="")]))

    assert out["ok"] is False
    assert "tasks.1.owner" in out["field_errors"]
    assert _counts() == before


def test_unknown_group_owner_refused(manager: User) -> None:
    before = _counts()

    out = save_template(manager, None, _values(tasks=[_row("Эхний", owner="group:999999")]))

    assert out["ok"] is False
    assert "tasks.0.owner" in out["field_errors"]
    assert _counts() == before


def test_second_default_for_kind_refused_with_model_message(manager: User) -> None:
    ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Анхны үндсэн", is_default=True)
    before = _counts()

    out = save_template(manager, None, _values(name="Хоёр дахь үндсэн", is_default=True))

    assert out["ok"] is False
    assert DUPLICATE_DEFAULT_MESSAGE in _messages(out)
    assert _counts() == before


def test_reasons_of_other_kind_refused(manager: User) -> None:
    fired = FiredReason.objects.create(name="Гэрээ дууссан")
    before = _counts()

    out = save_template(
        manager,
        None,
        _values(kind=ChecklistKind.ONBOARDING, name="Буруу шалтгаан", reasons=[str(fired.pk)]),
    )

    assert out["ok"] is False
    assert out["field_errors"]["reasons"] == [OTHER_KIND_MESSAGE]
    assert _counts() == before


def test_negative_due_offset_saved(manager: User) -> None:
    out = save_template(manager, None, _values(tasks=[_row("Өмнө", due="-3")]))

    assert out["ok"] is True
    assert ChecklistTemplateTask.objects.get(template_id=out["id"]).due_offset_days == -3


def test_title_over_200_refused(manager: User) -> None:
    before = _counts()

    out = save_template(manager, None, _values(tasks=[_row("я" * 201)]))

    assert out["ok"] is False
    assert "tasks.0.title" in out["field_errors"]
    assert _counts() == before


def test_refused_save_writes_nothing(manager: User) -> None:
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Хадгалагдсан")
    kept = _task(template, 0, "Хэвээр")
    before = _counts()

    out = save_template(
        manager,
        template.pk,
        _values(name="", tasks=[_row("Өөрчлөгдсөн", id=kept.pk), _row("Шинэ", owner="")]),
    )

    assert out["ok"] is False
    assert _counts() == before
    kept.refresh_from_db()
    assert kept.title == "Хэвээр"
    assert ChecklistTemplate.objects.get(pk=template.pk).name == "Хадгалагдсан"


def test_one_logentry_addition_then_change(manager: User) -> None:
    template_type = ContentType.objects.get_for_model(ChecklistTemplate)

    added = save_template(manager, None, _values(name="Нэмсэн", tasks=[_row()]))
    assert added["ok"] is True
    pk = str(added["id"])
    assert list(
        AdminAction.objects.filter(content_type=template_type, object_id=pk).values_list("action_flag", flat=True)
    ) == [ADDITION]

    changed = save_template(manager, added["id"], _values(name="Засагдсан", tasks=[_row()]))
    assert changed["ok"] is True
    flags = list(
        AdminAction.objects.filter(content_type=template_type, object_id=pk)
        .order_by("action_time", "pk")
        .values_list("action_flag", flat=True)
    )
    assert flags == [ADDITION, CHANGE]
    assert AdminAction.objects.filter(content_type=template_type, object_id=pk).first().user_id == manager.pk


def test_view_only_save_403(manager: User, monkeypatch: pytest.MonkeyPatch) -> None:
    """The templates have one right for every action, so a view-only user is simulated by allowing only "view"."""
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Зөвхөн харах")
    monkeypatch.setattr(checklists_service, "can", lambda user, model, action, obj=None: action == "view")
    before = _counts()

    with pytest.raises(PermissionDenied):
        save_template(manager, None, _values(name="Нэмэх оролдлого"))
    with pytest.raises(PermissionDenied):
        save_template(manager, template.pk, _values(name="Засах оролдлого"))
    assert _counts() == before


def test_delete_removes_tasks_keeps_started_checklists(manager: User) -> None:
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.OFFBOARDING, name="Устах загвар")
    _task(template, 0, "Нэг")
    _task(template, 1, "Хоёр")
    employee = Employee.objects.create(given_name="Жагсаалтын ажилтан")
    started = Checklist.objects.create(
        employee=employee,
        kind=ChecklistKind.OFFBOARDING,
        template=template,
        template_name="Устах загвар",
        anchor_day=date(2026, 12, 1),
    )

    delete_template(manager, template.pk)

    assert not ChecklistTemplate.objects.filter(pk=template.pk).exists()
    assert not ChecklistTemplateTask.objects.filter(template_id=template.pk).exists()
    started.refresh_from_db()
    assert started.template_id is None
    assert started.template_name == "Устах загвар"
    template_type = ContentType.objects.get_for_model(ChecklistTemplate)
    assert AdminAction.objects.filter(
        content_type=template_type, object_id=str(template.pk), action_flag=DELETION
    ).exists()


def test_delete_without_right_403(manager: User, monkeypatch: pytest.MonkeyPatch) -> None:
    """A user who may view the templates but not delete them: simulated by allowing only "view" (see
    test_view_only_save_403). A user with no right at all gets 404, see test_delete_without_right_is_404."""
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Устгахгүй")
    monkeypatch.setattr(checklists_service, "can", lambda user, model, action, obj=None: action == "view")

    with pytest.raises(PermissionDenied):
        delete_template(manager, template.pk)
    assert ChecklistTemplate.objects.filter(pk=template.pk).exists()


def test_delete_without_right_is_404() -> None:
    outsider = _user("checklist_save_outsider", perm=False)
    template = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Нууц устгах")

    with pytest.raises(Http404):
        delete_template(outsider, template.pk)
    assert ChecklistTemplate.objects.filter(pk=template.pk).exists()


def test_delete_missing_template_404(manager: User) -> None:
    with pytest.raises(Http404):
        delete_template(manager, 999999)
