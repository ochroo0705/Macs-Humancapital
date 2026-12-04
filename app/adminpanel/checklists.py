"""Request-free service for the checklist template editor of the admin panel. This file holds the load half
(list_templates and load_template) and the save and delete half (save_template and delete_template). Every call takes
a User and plain values, never an HttpRequest. Rights come from adminpanel.rights (the ChecklistTemplate ModelAdmin: the
manage_checklists right). The form choices and the row rules come from checklists.forms."""

from typing import Any, TypedDict

from accounts.models import User
from checklists.forms import (
    MANAGER_OWNER,
    ChecklistTemplateForm,
    ChecklistTemplateTaskForm,
    owner_choices,
    template_match_choices,
)
from checklists.models import ChecklistKind, ChecklistTemplate, ChecklistTemplateTask
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.admin.utils import construct_change_message
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied
from django.db import transaction
from django.db.models import Count
from django.http import Http404

from adminpanel.rights import NOT_FOUND_MESSAGE, Action, can
from adminpanel.service import SaveResult


class TemplateRow(TypedDict):
    id: int
    name: str
    kind: str
    kind_label: str
    is_default: bool
    active: bool
    task_count: int


class TemplateList(TypedDict):
    rows: list[TemplateRow]
    can_add: bool


class TaskRowOut(TypedDict):
    id: int | None
    title: str
    owner: str
    due_offset_days: int
    required: bool


class TemplateFormOut(TypedDict):
    id: int | None
    kind: str
    name: str
    is_default: bool
    active: bool
    reasons: list[str]
    tasks: list[TaskRowOut]
    kinds: list[tuple[str, str]]
    reason_choices: dict[str, list[tuple[str, str]]]
    owner_choices: list[tuple[str, str]]
    can_change: bool
    can_delete: bool


def _check(user: User, action: Action, obj: ChecklistTemplate | None = None) -> None:
    """A template the user may not view is a 404 (the screen is hidden); a view the user may not do `action` on is a
    403."""
    if not can(user, ChecklistTemplate, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    if not can(user, ChecklistTemplate, action, obj):
        raise PermissionDenied


def _row_or_404(pk: int) -> ChecklistTemplate:
    row = ChecklistTemplate.objects.filter(pk=pk).first()
    if row is None:
        raise Http404(NOT_FOUND_MESSAGE)
    return row


def _kind_label(kind: str) -> str:
    return str(ChecklistKind(kind).label)


def list_templates(user: User, kind: str = "", active: str = "") -> TemplateList:
    """Every checklist template with its task count, from one annotated query, ordered by kind then name. `kind` and
    `active` filter as the Django list filters ("1" or "0" for active; "" for all)."""
    _check(user, "view")
    templates = ChecklistTemplate.objects.annotate(task_count=Count("tasks")).order_by("kind", "name")
    if kind:
        templates = templates.filter(kind=kind)
    if active == "1":
        templates = templates.filter(active=True)
    elif active == "0":
        templates = templates.filter(active=False)
    return TemplateList(
        rows=[
            TemplateRow(
                id=template.pk,
                name=template.name,
                kind=template.kind,
                kind_label=_kind_label(template.kind),
                is_default=template.is_default,
                active=template.active,
                task_count=template.task_count,
            )
            for template in templates
        ],
        can_add=can(user, ChecklistTemplate, "add"),
    )


def _owner(group_id: int | None, manager: bool) -> str:
    return MANAGER_OWNER if manager else f"group:{group_id}"


def load_template(user: User, pk: int | None) -> TemplateFormOut:
    """The form for one template, or the add form when pk is None (needs the add right). Tasks come in stored order."""
    reason_choices = {str(kind): template_match_choices(str(kind)) for kind in ChecklistKind.values}
    kinds = [(str(value), str(label)) for value, label in ChecklistKind.choices]
    if pk is None:
        _check(user, "add")
        return TemplateFormOut(
            id=None,
            kind=ChecklistKind.values[0],
            name="",
            is_default=False,
            active=True,
            reasons=[],
            tasks=[],
            kinds=kinds,
            reason_choices=reason_choices,
            owner_choices=owner_choices(),
            can_change=can(user, ChecklistTemplate, "change"),
            can_delete=False,
        )
    _check(user, "view")
    row = _row_or_404(pk)
    return TemplateFormOut(
        id=row.pk,
        kind=row.kind,
        name=row.name,
        is_default=row.is_default,
        active=row.active,
        reasons=[str(reason) for reason in row.reasons],
        tasks=[
            TaskRowOut(
                id=task.pk,
                title=task.title,
                owner=_owner(task.group_id, task.manager),
                due_offset_days=task.due_offset_days,
                required=task.required,
            )
            for task in row.tasks.all()
        ],
        kinds=kinds,
        reason_choices=reason_choices,
        owner_choices=owner_choices(),
        can_change=can(user, ChecklistTemplate, "change", row),
        can_delete=can(user, ChecklistTemplate, "delete", row),
    )


def _task_instance(
    template: ChecklistTemplate, stored: dict[int, ChecklistTemplateTask], row_id: int | None
) -> ChecklistTemplateTask:
    """The stored task a row names, when it belongs to this template and no earlier row took it; otherwise a new task.
    `stored` is this template's own tasks, so another template's task id is never adopted."""
    existing = stored.pop(row_id, None) if row_id is not None else None
    return existing if existing is not None else ChecklistTemplateTask(template=template)


def _task_data(index: int, row: dict[str, Any]) -> dict[str, Any]:
    """The POST-style data for one task row. The position is the row index: the order the user sees."""
    return {
        "position": index,
        "title": row["title"],
        "owner": row["owner"],
        "due_offset_days": row["due_offset_days"],
        "required": bool(row["required"]),
    }


def _refusal(template_form: ChecklistTemplateForm, task_forms: list[ChecklistTemplateTaskForm]) -> SaveResult:
    """The refused answer: template field errors by name, a task row's field errors as `tasks.<index>.<field>`, a task
    row's own non-field errors as `tasks.<index>`, and the template's non-field errors as form_errors."""
    field_errors: dict[str, list[str]] = {
        name: [str(message) for message in messages]
        for name, messages in template_form.errors.items()
        if name != NON_FIELD_ERRORS
    }
    for index, form in enumerate(task_forms):
        for name, messages in form.errors.items():
            key = f"tasks.{index}" if name == NON_FIELD_ERRORS else f"tasks.{index}.{name}"
            field_errors.setdefault(key, []).extend(str(message) for message in messages)
    return SaveResult(
        ok=False,
        id=None,
        form_errors=[str(message) for message in template_form.non_field_errors()],
        field_errors=field_errors,
    )


def save_template(user: User, pk: int | None, values: dict[str, Any]) -> SaveResult:
    """Save one template with its task rows. pk None adds a template (needs the add right); a pk edits one (needs the
    view and the change right, else 404 or 403). All forms are checked before anything is written; a refused save
    answers ok False and writes nothing. Inside one transaction the template is saved, the stored tasks missing from
    the sent rows are deleted, and the rows are saved with position = their index. One Django admin LogEntry is
    written for the saving user."""
    is_add = pk is None
    if is_add:
        _check(user, "add")
        template = ChecklistTemplate()
        stored: dict[int, ChecklistTemplateTask] = {}
    else:
        _check(user, "view")
        template = _row_or_404(pk)
        _check(user, "change", template)
        stored = {task.pk: task for task in template.tasks.all()}

    template_form = ChecklistTemplateForm(
        data={
            "kind": values["kind"],
            "name": values["name"],
            "is_default": values["is_default"],
            "active": values["active"],
            "reasons": values["reasons"],
        },
        instance=template,
    )
    rows: list[dict[str, Any]] = values["tasks"]
    task_forms = [
        ChecklistTemplateTaskForm(
            data=_task_data(index, row),
            instance=_task_instance(template, stored, row["id"]),
        )
        for index, row in enumerate(rows)
    ]
    # Every form is validated (no short circuit), so every row's errors reach the screen at once.
    results = [template_form.is_valid()] + [form.is_valid() for form in task_forms]
    if not all(results):
        return _refusal(template_form, task_forms)

    with transaction.atomic():
        saved = template_form.save()
        kept_ids = [form.instance.pk for form in task_forms if form.instance.pk is not None]
        saved.tasks.exclude(pk__in=kept_ids).delete()
        for form in task_forms:
            task = form.save(commit=False)
            task.template = saved
            task.save()
        LogEntry.objects.log_actions(
            user.pk,
            [saved],
            ADDITION if is_add else CHANGE,
            construct_change_message(template_form, None, is_add),
            single_object=True,
        )
    return SaveResult(ok=True, id=saved.pk, form_errors=[], field_errors={})


def delete_template(user: User, pk: int) -> None:
    """Delete one template. Its tasks go with it (CASCADE); a checklist already started from it keeps its own copy
    (Checklist.template is SET_NULL, and template_name is kept). No task row is referenced by another model, so
    nothing refuses the delete. Needs the view and the delete right: 404 when the user may not view, 403 when the user
    may view but not delete. The log line is written before the delete, in the same transaction."""
    _check(user, "view")
    template = _row_or_404(pk)
    _check(user, "delete", template)
    with transaction.atomic():
        LogEntry.objects.log_actions(user.pk, [template], DELETION, "", single_object=True)
        template.delete()
