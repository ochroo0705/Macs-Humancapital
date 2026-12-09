"""The employee page's checklist panels: the context `section_context` builds for the page (no HTTP here)."""

from dataclasses import dataclass
from datetime import date

from accounts.models import User
from django.db.models import Case, When
from employees.models import Employee

from checklists import access
from checklists.models import Checklist, ChecklistKind, ChecklistState, ChecklistTask
from checklists.services import lifecycle, owners


@dataclass(frozen=True)
class TaskRow:
    task: ChecklistTask
    owner_label: str
    overdue: bool
    can_tick: bool
    can_untick: bool


def _static_label(task: ChecklistTask) -> str:
    if task.group is not None:
        return task.group.name
    if task.manager:
        return owners.RULE_LABELS[owners.RULE_MANAGER]
    return owners.ADMIN_FALLBACK_LABEL  # the role was deleted: the task falls to Admin


def _rows(user: User, checklist: Checklist, day: date) -> list[TaskRow]:
    tasks = list(checklist.tasks.select_related("group", "done_by", "checklist__employee"))
    open_tasks = [task for task in tasks if task.done_at is None]
    resolved = owners.owners_many(open_tasks, day) if checklist.state == ChecklistState.OPEN else {}
    tickable = owners.can_tick_many(user, open_tasks, resolved)  # one batch for the panel: no per-row queries
    may_untick = access.can_untick(user) and checklist.event_id is None
    rows: list[TaskRow] = []
    for task in tasks:
        label = _static_label(task)
        if task.pk in resolved and resolved[task.pk].rule == owners.RULE_ADMIN:
            label = owners.ADMIN_FALLBACK_LABEL
        rows.append(
            TaskRow(
                task=task,
                owner_label=label,
                overdue=task.done_at is None and task.due_on < day,
                can_tick=tickable.get(task.pk, False),
                can_untick=may_untick and task.done_at is not None,
            )
        )
    return rows


_PANELS: dict[str, dict[str, str]] = {
    ChecklistKind.ONBOARDING: {"heading": "Ажилд орох жагсаалт", "date_caption": "эхлэх огноо"},
    ChecklistKind.OFFBOARDING: {"heading": "Ажлаас гарах жагсаалт", "date_caption": "сүүлийн ажлын өдөр"},
}


def _panel(
    user: User, kind: str, checklist: Checklist | None, employee: Employee, day: date
) -> dict[str, object] | None:
    """One panel's context, or None when the user sees nothing of it."""
    wording = _PANELS[kind]
    if checklist is None:
        # Only offboarding is started by hand (onboarding starts itself at the hire).
        if kind == ChecklistKind.OFFBOARDING and access.can_start(user):
            if lifecycle.template_for(ChecklistKind.OFFBOARDING, None) is not None:
                return {"kind": kind, **wording, "checklist": None, "can_start": True, "today": day}
        return None
    if not access.can_view(user, checklist, day):
        return None
    rows = _rows(user, checklist, day)
    return {
        "kind": kind,
        **wording,
        "checklist": checklist,
        "rows": rows,
        "total": len(rows),
        "done": sum(1 for row in rows if row.task.done_at is not None),
        "can_start": False,
        "can_cancel": checklist.state == ChecklistState.OPEN and checklist.event_id is None and access.can_cancel(user),
        "today": day,
    }


def section_context(user: User, employee: Employee, day: date) -> dict[str, object]:
    """Context of the employee page's checklist panels: `checklist_panels`, one per kind the user may see.

    Per kind the panel shows the open checklist, else the latest finished one (cancelled ones are hidden). Offboarding
    with none shows a start button to a user who may record a termination, when a template applies; onboarding never
    does. `checklist_visible` is False when there is no panel.
    """
    # One query for every kind: per kind the open checklist first, else the newest finished one.
    chosen: dict[str, Checklist] = {}
    for checklist in (
        Checklist.objects.filter(employee=employee)
        .exclude(state=ChecklistState.CANCELLED)
        .order_by(Case(When(state=ChecklistState.OPEN, then=0), default=1), "-created_at", "-pk")
    ):
        chosen.setdefault(checklist.kind, checklist)
    panels = [
        panel
        for kind in (ChecklistKind.ONBOARDING, ChecklistKind.OFFBOARDING)
        if (panel := _panel(user, kind, chosen.get(kind), employee, day)) is not None
    ]
    return {"checklist_visible": bool(panels), "checklist_panels": panels}
