"""GET /api/v1/admin-checklists, GET /api/v1/admin-checklists/form, and the writes (POST add, POST edit, POST delete) of
the checklist template editor. The rules come from adminpanel.checklists; these tests pin the shapes, the rights (403
"forbidden" for a non-staff user, 404 for a user without the manage_checklists right) and the refused saves (200, ok
false, nothing written). The no-store header of the form is checked here."""

from typing import Any

import adminpanel.checklists as checklists_service
import pytest
from accounts import roles
from accounts.models import User
from checklists.forms import MANAGER_OWNER
from checklists.models import ChecklistKind, ChecklistTemplate, ChecklistTemplateTask
from django.contrib.auth.models import Group, Permission
from django.test import Client

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
TEMPLATES = "/api/v1/admin-checklists"
NOT_LOGGED_IN = {"field_errors": {}, "form_errors": ["Нэвтрэх шаардлагатай."], "code": "not_authenticated"}
FORBIDDEN = {"field_errors": {}, "form_errors": ["Хандах эрх байхгүй."], "code": "forbidden"}
NOT_FOUND = {"field_errors": {}, "form_errors": ["Хуудас олдсонгүй"]}


def _user(name: str, group: str | None = None, staff: bool = True, manage: bool = False) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_staff=staff)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    if manage:
        user.user_permissions.add(
            Permission.objects.get(content_type__app_label="checklists", codename="manage_checklists")
        )
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _post(client: Client, path: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(path, body or {}, content_type="application/json")


def _row(
    title: str = "Даалгавар", owner: str = MANAGER_OWNER, due: int | str = 0, required: bool | str = True
) -> dict[str, Any]:
    return {"id": None, "title": title, "owner": owner, "due_offset_days": due, "required": required}


def _values(name: str = "Загвар", tasks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "kind": ChecklistKind.ONBOARDING,
        "name": name,
        "is_default": False,
        "active": True,
        "reasons": [],
        "tasks": tasks if tasks is not None else [],
    }


@pytest.fixture(autouse=True)
def _no_seeded_templates() -> None:
    """Migration checklists 0005 seeds a starter template; these tests count their own rows only."""
    ChecklistTemplate.objects.all().delete()


@pytest.fixture
def manager() -> User:
    return _user("admin_checklists_api_manager", manage=True)


@pytest.fixture
def template() -> ChecklistTemplate:
    row = ChecklistTemplate.objects.create(kind=ChecklistKind.ONBOARDING, name="Анхны загвар")
    ChecklistTemplateTask.objects.create(template=row, position=0, title="Анхны даалгавар", manager=True)
    return row


def test_anonymous_is_401() -> None:
    response = Client().get(TEMPLATES)
    assert response.status_code == 401
    assert response.json() == NOT_LOGGED_IN


def test_non_staff_403_on_every_route(template: ChecklistTemplate) -> None:
    outsider = _client(_user("admin_checklists_api_outsider", staff=False, manage=True))
    checks = [
        outsider.get(TEMPLATES),
        outsider.get(f"{TEMPLATES}/form"),
        _post(outsider, TEMPLATES, _values()),
        _post(outsider, f"{TEMPLATES}/{template.pk}", _values()),
        _post(outsider, f"{TEMPLATES}/{template.pk}/delete"),
    ]
    for response in checks:
        assert response.status_code == 403
        assert response.json() == FORBIDDEN
    assert ChecklistTemplate.objects.filter(pk=template.pk).exists()


def test_hr_role_without_manage_checklists_gets_404(template: ChecklistTemplate) -> None:
    hr = _client(_user("admin_checklists_api_hr", roles.HR))
    listed = hr.get(TEMPLATES)
    assert listed.status_code == 404
    assert listed.json() == NOT_FOUND
    form = hr.get(f"{TEMPLATES}/form")
    assert form.status_code == 404
    assert form.json() == NOT_FOUND
    added = _post(hr, TEMPLATES, _values())
    assert added.status_code == 404
    assert added.json() == NOT_FOUND
    assert ChecklistTemplate.objects.count() == 1


def test_get_list_and_form_no_store(manager: User, template: ChecklistTemplate) -> None:
    client = _client(manager)
    listed = client.get(TEMPLATES, {"kind": ChecklistKind.ONBOARDING, "active": "1"})
    assert listed.status_code == 200
    body = listed.json()
    assert set(body) == {"rows", "can_add"}
    assert body["can_add"] is True
    assert body["rows"] == [
        {
            "id": template.pk,
            "name": "Анхны загвар",
            "kind": ChecklistKind.ONBOARDING,
            "kind_label": str(ChecklistKind.ONBOARDING.label),
            "is_default": False,
            "active": True,
            "task_count": 1,
        }
    ]

    add_form = client.get(f"{TEMPLATES}/form")
    assert add_form.status_code == 200
    assert add_form["Cache-Control"] == "no-store"
    assert add_form.json()["id"] is None

    edit_form = client.get(f"{TEMPLATES}/form", {"pk": str(template.pk)})
    assert edit_form.status_code == 200
    assert edit_form["Cache-Control"] == "no-store"
    edit_body = edit_form.json()
    assert edit_body["id"] == template.pk
    assert edit_body["tasks"][0]["title"] == "Анхны даалгавар"
    assert edit_body["tasks"][0]["owner"] == MANAGER_OWNER


def test_post_add_returns_ok_and_id(manager: User) -> None:
    client = _client(manager)
    response = _post(client, TEMPLATES, _values(tasks=[_row("Нэгдүгээр"), _row("Хоёрдугаар", due=-3)]))
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert isinstance(body["id"], int)
    assert body["form_errors"] == []
    assert body["field_errors"] == {}
    saved = ChecklistTemplate.objects.get(pk=body["id"])
    assert [(task.title, task.position, task.due_offset_days) for task in saved.tasks.order_by("position")] == [
        ("Нэгдүгээр", 0, 0),
        ("Хоёрдугаар", 1, -3),
    ]


def test_post_coerces_numeric_string_offset_and_string_bool(manager: User) -> None:
    client = _client(manager)
    response = _post(client, TEMPLATES, _values(tasks=[_row(due="4", required="false")]))
    assert response.status_code == 200
    assert response.json()["ok"] is True
    task = ChecklistTemplateTask.objects.get()
    assert task.due_offset_days == 4
    assert task.required is False


def test_bad_offset_type_is_400_not_500(manager: User) -> None:
    client = _client(manager)
    response = _post(client, TEMPLATES, _values(tasks=[_row(due="много")]))
    assert response.status_code == 400
    assert ChecklistTemplate.objects.count() == 0


def test_post_refused_200_ok_false_writes_nothing(manager: User, template: ChecklistTemplate) -> None:
    client = _client(manager)
    response = _post(client, f"{TEMPLATES}/{template.pk}", _values(name="Шинэ нэр", tasks=[_row(owner="")]))
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["id"] is None
    assert any(key.startswith("tasks.0") for key in body["field_errors"])
    template.refresh_from_db()
    assert template.name == "Анхны загвар"
    assert template.tasks.count() == 1


def test_post_edit_wrong_pk_404(manager: User) -> None:
    response = _post(_client(manager), f"{TEMPLATES}/999999", _values())
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_view_only_post_403(monkeypatch: pytest.MonkeyPatch, template: ChecklistTemplate) -> None:
    """Templates have one right (manage_checklists) for view, add, change and delete, so a view-only user is simulated
    by allowing only the view check, as the service tests do."""
    monkeypatch.setattr(checklists_service, "can", lambda user, model, action, obj=None: action == "view")
    viewer = _client(_user("admin_checklists_api_viewer"))
    added = _post(viewer, TEMPLATES, _values())
    assert added.status_code == 403
    assert added.json() == FORBIDDEN
    edited = _post(viewer, f"{TEMPLATES}/{template.pk}", _values(name="Өөр"))
    assert edited.status_code == 403
    assert edited.json() == FORBIDDEN
    deleted = _post(viewer, f"{TEMPLATES}/{template.pk}/delete")
    assert deleted.status_code == 403
    assert ChecklistTemplate.objects.filter(pk=template.pk).exists()


def test_delete_removes_template_and_tasks(manager: User, template: ChecklistTemplate) -> None:
    response = _post(_client(manager), f"{TEMPLATES}/{template.pk}/delete")
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert not ChecklistTemplate.objects.filter(pk=template.pk).exists()
    assert not ChecklistTemplateTask.objects.exists()


def test_delete_unknown_pk_404(manager: User) -> None:
    response = _post(_client(manager), f"{TEMPLATES}/999999/delete")
    assert response.status_code == 404
    assert response.json() == NOT_FOUND
