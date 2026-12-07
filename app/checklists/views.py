"""Checklist views: the employee page panel, and the POST-only tick, untick and start.

A user who may not see or do something gets 404, so the answer never says that a task or checklist exists.
"""

from datetime import date

from accounts.models import User
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from employees.models import Employee

from checklists import access
from checklists.services import actions, lifecycle, owners
from checklists.services.section import section_context  # noqa: F401 (re-exported: same name as before the move)


def _user(request: HttpRequest) -> User:
    assert isinstance(request.user, User)  # noqa: S101
    return request.user


def today() -> date:
    return timezone.localdate()


def _back(request: HttpRequest, user: User, employee: Employee) -> HttpResponse:
    """Where a POST returns to: a local `next` address, else the employee's Work tab, else «Миний хуудас»."""
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=False):
        return redirect(target)
    if access.can_see_employee(user, employee):
        return redirect(reverse("employees:detail", args=[employee.pk]) + "#work")
    return redirect("me")


@login_required
@require_POST
def tick(request: HttpRequest, pk: int) -> HttpResponse:
    user = _user(request)
    try:
        task = lifecycle.tick_for(user, pk, today())
    except lifecycle.ChecklistError as error:
        return HttpResponse(error.message, status=409)
    return _back(request, user, task.checklist.employee)


@login_required
@require_POST
def untick(request: HttpRequest, pk: int) -> HttpResponse:
    user = _user(request)
    try:
        task = actions.untick_for(user, pk, today())
    except lifecycle.ChecklistError as error:
        return HttpResponse(error.message, status=409)
    return _back(request, user, task.checklist.employee)


@login_required
@require_POST
def cancel(request: HttpRequest, pk: int) -> HttpResponse:
    user = _user(request)
    try:
        checklist = actions.cancel_for(user, pk, today())
    except lifecycle.ChecklistError as error:
        return HttpResponse(error.message, status=409)
    return _back(request, user, checklist.employee)


@login_required
def mine(request: HttpRequest) -> HttpResponse:
    """The user's own open tasks. Works without an employee record (an Admin has none), unlike «Миний хуудас»."""
    user = _user(request)
    day = today()
    rows = (
        [{"task": task, "overdue": task.due_on < day} for task in owners.my_tasks(user, day)]
        if owners.may_have_tasks(user, day)
        else []
    )
    return render(request, "checklists/mine.html", {"tasks": rows})


@login_required
@require_POST
def start(request: HttpRequest, employee_id: int) -> HttpResponse:
    user = _user(request)
    try:
        employee = actions.start_offboarding(user, employee_id, request.POST.get("anchor_day", ""))
    except actions.ActionError as error:
        return HttpResponseBadRequest(error.message)
    return _back(request, user, employee)
