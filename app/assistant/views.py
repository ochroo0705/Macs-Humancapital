"""The help assistant's views: the ask view (one question in, one answer card out, htmx, posted from the Ctrl+K palette)
and the pick view (a row chosen from a table answer's buttons, settled without the model or a log row)."""

import json
from collections.abc import Callable
from urllib.parse import urlencode

from accounts.models import User
from django.contrib.auth.decorators import login_required
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    JsonResponse,
)
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST
from employees.palette import PersonHit

from assistant.actions import field_address, leave_address

# The MAX_* names stay importable from this module (the tests and the card service share them).
from assistant.answer_card import (  # noqa: F401
    MAX_BY,
    MAX_PREV,
    MAX_REST,
    MAX_VALUE,
    choices_of,
)
from assistant.answer_card import (
    chart_of as _chart,
)
from assistant.answer_card import (
    clean_query as _clean_query,
)
from assistant.models import Outcome
from assistant.people import PEOPLE_SHOWN
from assistant.pick import PickError, PickInput, pick_answer, verify_answer
from assistant.providers import get_provider
from assistant.services import Answer, answer
from assistant.tables import TableAnswer


def _person_context(result: Answer) -> dict[str, object]:
    """The card's people links for a person-bound answer. One person opens the page (`person_one`); several are listed
    (`person_rows`, at most PEOPLE_SHOWN, `person_more` when there are more). The job line skips empty parts."""
    entry = result.entry
    if result.outcome != Outcome.ANSWERED or entry is None or not entry.person:
        return {}
    rows = [
        {
            "hit": hit,
            "url": entry.person_url(hit.employee.pk),
            "job": " · ".join(part for part in (hit.position, hit.department) if part),
        }
        for hit in result.people[:PEOPLE_SHOWN]
    ]
    if len(result.people) == 1:
        return {"person_one": rows[0]}
    return {"person_rows": rows, "person_more": len(result.people) > PEOPLE_SHOWN}


def _job(hit: PersonHit) -> str:
    """The position and department of a person, joined; empty parts are skipped."""
    return " · ".join(part for part in (hit.position, hit.department) if part)


def _action_rows(people: tuple[PersonHit, ...], address: Callable[[int], str]) -> dict[str, object]:
    """The rows of a pick: one link per person, each to its own address. Nothing is opened by a pick."""
    rows = [{"hit": hit, "url": address(hit.employee.pk), "job": _job(hit)} for hit in people[:PEOPLE_SHOWN]]
    return {"action_rows": rows, "action_more": len(people) > PEOPLE_SHOWN}


def _action_context(result: Answer) -> dict[str, object]:
    """The action card's people. One person (a field value, or a leave form that names one) is `action_person`; a pick
    lists its people as `action_rows`. The field's value and the form's link are read from the answer itself."""
    if result.outcome != Outcome.ACTION:
        return {}
    if result.field is not None:
        field = result.field
        if field.status in ("value", "empty"):
            return {"action_person": {"hit": field.people[0], "job": _job(field.people[0])}}
        if field.status == "pick":
            return _action_rows(field.people, lambda pk: field_address(pk, field.field_key))
        return {}
    leave = result.leave
    if leave is None:
        return {}
    if leave.status == "pick":
        return _action_rows(leave.people, lambda pk: leave_address(pk, leave.shared))
    if leave.people:
        return {"action_person": {"hit": leave.people[0], "job": _job(leave.people[0])}}
    return {}


def _choices(ta: TableAnswer) -> list[dict[str, str]]:
    """The buttons of an ask for the Django card: the candidates of `choices_of`, each body urlencoded as the pick view
    reads it (JSON rest with ensure_ascii=False)."""
    return [
        {
            "name": choice.name,
            "body": urlencode(
                {
                    "query": choice.pick.query,
                    "param": choice.pick.param,
                    "id": choice.pick.id,
                    "rest": json.dumps([list(pair) for pair in choice.pick.rest], ensure_ascii=False),
                    "want": choice.pick.want,
                    "chart_kind": choice.pick.chart_kind,
                    "chart_by": choice.pick.chart_by,
                }
            ),
        }
        for choice in choices_of(ta)
    ]


def _card(request: HttpRequest, result: Answer) -> HttpResponse:
    """The answer card. A table answer adds its pick buttons (`choices`) and its chart button (`chart`) for the card's
    template. A governed SQL answer adds `workspace_ok`: the viewer may open it in the workspace (the card's button)."""
    context: dict[str, object] = {"result": result, **_person_context(result), **_action_context(result)}
    if result.table is not None:
        context["choices"] = _choices(result.table)
        user = request.user
        assert isinstance(user, User)
        context["chart"] = _chart(user, result.table)
    if result.outcome == Outcome.SQL:
        from assistant.ws_views import can_use_workspace  # imported here: ws_views loads the workspace service layer

        context["workspace_ok"] = can_use_workspace(request.user)  # fails closed; never raises for a non-User
    return render(request, "assistant/_answer.html", context)


@login_required
@require_POST
def ask(request: HttpRequest) -> HttpResponse:
    question = request.POST.get("q", "").strip()
    if not question:
        return HttpResponseBadRequest()
    provider = get_provider()
    if provider is None:
        raise Http404
    assert isinstance(request.user, User)
    previous = _clean_query(request.POST.get("prev", ""))
    result = answer(request.user, question, timezone.localdate(), provider, previous)
    return _card(request, result)


@login_required
@require_POST
def pick(request: HttpRequest) -> HttpResponse:
    """A candidate chosen from an ambiguous table answer: the query gets the chosen row's id, the parts still to settle
    are settled, and the same card is returned. No model call and no log row."""
    user = request.user
    assert isinstance(user, User)
    data = PickInput(
        query=request.POST.get("query", ""),
        param=request.POST.get("param", ""),
        id_text=request.POST.get("id", ""),
        rest=request.POST.get("rest", "[]"),
        want=request.POST.get("want", ""),
        chart_kind=request.POST.get("chart_kind", ""),
        chart_by=request.POST.get("chart_by", ""),
    )
    try:
        result = pick_answer(user, data)
    except PickError:
        return HttpResponseBadRequest()
    return _card(request, result)


@login_required
@require_POST
def sql_verify(request: HttpRequest) -> JsonResponse:
    """The asker marks their own governed SQL answer as correct (see assistant.pick.verify_answer). Every refusal is
    {"ok": false}."""
    user = request.user
    assert isinstance(user, User)
    return JsonResponse({"ok": verify_answer(user, request.POST.get("question_id", ""))})
