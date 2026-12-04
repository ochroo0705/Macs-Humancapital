"""The checklist template editor's API under /api/v1/admin-checklists: the list of templates, the form of one
template (or the add form), and the writes (add, edit, delete) as the React admin screens read them. The rules come
from adminpanel.checklists; this module reads the request and presents the answer.

GET /admin-checklists?kind=&active= (the list), GET /admin-checklists/form?pk= (the add form, or the edit form with pk).
The form answers Cache-Control: no-store.

Writes: POST /admin-checklists (add, JSON = the template's values: kind, name, is_default, active, reasons, tasks),
POST /admin-checklists/{pk} (edit, the same body) and POST /admin-checklists/{pk}/delete. A refused save (an invalid
form or task row) answers 200 with ok false and writes nothing.

Every route needs a signed-in user (401 otherwise). A non-staff user is 403 "forbidden" on every route (the shared staff
gate of api.popups, run before any service). A template the user may not see is 404; a visible template the user may
not do the action on is 403 "forbidden". The rights are checked by the services, never here.
"""

from typing import Any

from adminpanel.checklists import delete_template, list_templates, load_template, save_template
from django.http import HttpRequest, HttpResponse
from ninja import Router, Schema
from ninja.security import django_auth

from api.popups import service_errors, staff_user

admin_checklists_router = Router(tags=["admin-checklists"])


class TemplateChoiceOut(Schema):
    value: str
    label: str


class TemplateRowOut(Schema):
    id: int
    name: str
    kind: str
    kind_label: str
    is_default: bool
    active: bool
    task_count: int


class TemplateListOut(Schema):
    rows: list[TemplateRowOut]
    can_add: bool


class TaskRowOut(Schema):
    id: int | None  # the stored task's pk; None for a row that is not stored yet
    title: str
    owner: str  # "manager" or "group:<id>"
    due_offset_days: int
    required: bool


class TemplateFormOut(Schema):
    id: int | None  # the template's pk to send back on edit; None for the add form
    kind: str
    name: str
    is_default: bool
    active: bool
    reasons: list[str]  # the reasons as text: a fired reason's pk for offboarding, an employment type for onboarding
    tasks: list[TaskRowOut]
    kinds: list[TemplateChoiceOut]
    reason_choices: dict[str, list[TemplateChoiceOut]]  # by kind value: what a template of that kind can list
    owner_choices: list[TemplateChoiceOut]
    can_change: bool
    can_delete: bool


class TaskRowIn(Schema):
    id: int | None = None  # the stored task's pk when the row is an existing task; None for a new row
    title: str
    owner: str  # "manager" or "group:<id>"; "" is refused by the form
    due_offset_days: int  # a numeric string is read as a number; a negative offset is allowed
    required: bool


class TemplateValuesIn(Schema):
    kind: str
    name: str
    is_default: bool
    active: bool
    reasons: list[str]
    tasks: list[TaskRowIn]


class TemplateSaveOut(Schema):
    ok: bool
    id: int | None  # the saved template's pk; None when refused
    form_errors: list[str]
    field_errors: dict[str, list[str]]  # a task row's errors under tasks.<index>.<field>


class TemplateOkOut(Schema):
    ok: bool


def _choices(pairs: list[tuple[str, str]]) -> list[dict[str, str]]:
    return [{"value": value, "label": label} for value, label in pairs]


def _form_out(form: dict[str, Any]) -> dict[str, Any]:
    """The service's form with its (value, label) pairs as {value, label} objects, as the other API forms send them."""
    return {
        **form,
        "kinds": _choices(form["kinds"]),
        "reason_choices": {kind: _choices(pairs) for kind, pairs in form["reason_choices"].items()},
        "owner_choices": _choices(form["owner_choices"]),
    }


@admin_checklists_router.get("", response=TemplateListOut, auth=django_auth)
def templates_list(request: HttpRequest, kind: str = "", active: str = "") -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        return list_templates(user, kind=kind, active=active)


@admin_checklists_router.get("/form", response=TemplateFormOut, auth=django_auth)
def templates_form(request: HttpRequest, response: HttpResponse, pk: int | None = None) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        form = load_template(user, pk)
    response["Cache-Control"] = "no-store"
    return _form_out(dict(form))


@admin_checklists_router.post("", response=TemplateSaveOut, auth=django_auth)
def template_add(request: HttpRequest, payload: TemplateValuesIn) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        return save_template(user, None, payload.model_dump())


@admin_checklists_router.post("/{pk}", response=TemplateSaveOut, auth=django_auth)
def template_edit(request: HttpRequest, pk: int, payload: TemplateValuesIn) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        return save_template(user, pk, payload.model_dump())


@admin_checklists_router.post("/{pk}/delete", response=TemplateOkOut, auth=django_auth)
def template_delete(request: HttpRequest, pk: int) -> TemplateOkOut:
    user = staff_user(request)
    with service_errors():
        delete_template(user, pk)
    return TemplateOkOut(ok=True)
