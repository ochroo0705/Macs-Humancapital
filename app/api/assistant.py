"""The help assistant's API under /api/v1/assistant: the panel's ask, pick and verify routes, as the React panel
reads them.

- POST /ask: one question in (`q`, and `prev`, the earlier answer's address query), one answer card out. A blank
  question is a 400; a switched-off assistant (no provider) is a 404 with code "assistant_off".
- POST /pick: a row chosen from a table answer's buttons, settled without the model and without a log row.
- POST /verify: the asker marks their own governed SQL answer as correct; always 200 with {"ok": bool}.

The answer cards come from assistant.answer_card.card_of; the services do the work (assistant.services.answer,
assistant.pick). These routes only parse, call the services and map the dataclasses to the schemas.

Every answer is `Cache-Control: no-store`: a card depends on who asks. The 400 and 404 refusals of ask and pick are
built here (not by the API's error handler) so that they carry the same header. A 401 (no login) goes through the
error handler and has no answer data, as in palette.
"""

import json
from dataclasses import asdict

from assistant.answer_card import card_of, clean_query
from assistant.pick import PickError, PickInput, pick_answer, verify_answer
from assistant.providers import get_provider
from assistant.services import answer
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from ninja import Router, Schema
from ninja.security import django_auth
from pydantic import StrictInt

from api.palette import PaletteOpenOut
from api.popups import request_user

assistant_router = Router(tags=["assistant"])

EMPTY_QUESTION = "Асуултаа бичнэ үү."  # the same line the workspace chat shows for an empty box
ASSISTANT_OFF = "Энэ боломж одоогоор идэвхгүй байна. Байгууллагын тохиргооноос асаана."  # from _answer.html
BAD_PICK = "Сонголт буруу байна."  # new line: the Django pick view answers a bare 400 with no text


class AssistantAskIn(Schema):
    q: str
    prev: str = ""  # the earlier answer's address query; cut and checked by clean_query, never trusted


class AssistantPickIn(Schema):
    query: str
    param: str
    id: StrictInt | str  # the chosen row's id: the int the card sends back, or a string; a bool is refused
    rest: list[list[str]] = []  # the parts still to settle, as [param, value] pairs
    want: str = ""
    chart_kind: str = ""
    chart_by: str = ""


class AssistantVerifyIn(Schema):
    question_id: str


class AssistantVerifyOut(Schema):
    ok: bool


class AssistantLinkOut(Schema):
    path: str  # a relative path; the page draws it as a link only when it is a safe relative path
    label: str
    open: PaletteOpenOut | None  # where the link opens, as the palette's rows say it


class AssistantPersonOut(Schema):
    name: str
    job: str  # position and department joined with " · "; "" when both are empty
    initials: str
    left: bool  # the person has left the organisation
    link: AssistantLinkOut | None


class AssistantPickBodyOut(Schema):
    query: str
    param: str
    id: int
    rest: list[tuple[str, str]]  # the parts still to settle, as [param, value] pairs
    want: str
    chart_kind: str
    chart_by: str


class AssistantChoiceOut(Schema):
    name: str
    pick: AssistantPickBodyOut


class AssistantSqlOut(Schema):
    salary: bool  # the answer shows salary figures
    columns: list[tuple[str, bool]]  # (column title, is a salary column)
    rows: list[list[tuple[str, bool]]]  # (cell text, is a salary cell)
    shown: int  # rows shown
    total: int  # rows the query returned
    sql: str  # the checked SQL text
    caution: str


class AssistantCardOut(Schema):
    kind: str  # entry | table | field | leave | sql | message
    question_id: int
    context: str | None
    headline: str
    lines: list[str]
    note: str
    chips: list[str]
    people: list[AssistantPersonOut]
    people_more: bool
    links: list[AssistantLinkOut]
    choices: list[AssistantChoiceOut]
    not_applied: list[str]
    sql: AssistantSqlOut | None
    workspace_ok: bool
    can_verify: bool
    people_heading: str
    hint: str
    ask_note: str
    ask_more: str
    open_parts: list[str]
    more_note: str
    lead: str


def _refused(status: int, form_errors: list[str], code: str = "") -> HttpResponse:
    """A 400 or 404 of this API, in the error handler's body shape, marked no-store."""
    # Kept local on purpose: the API's ApiError handler does not set Cache-Control, and these answers need no-store.
    body: dict[str, object] = {"field_errors": {}, "form_errors": form_errors}
    if code:
        body["code"] = code
    response = JsonResponse(body, status=status)
    response["Cache-Control"] = "no-store"
    return response


@assistant_router.post("/ask", response={200: AssistantCardOut, 400: None, 404: None}, auth=django_auth)
def ask(request: HttpRequest, response: HttpResponse, payload: AssistantAskIn) -> HttpResponse | dict[str, object]:
    user = request_user(request)
    if not payload.q.strip():
        return _refused(400, [EMPTY_QUESTION])
    provider = get_provider()
    if provider is None:
        return _refused(404, [ASSISTANT_OFF], code="assistant_off")
    result = answer(user, payload.q, timezone.localdate(), provider, clean_query(payload.prev))
    response["Cache-Control"] = "no-store"
    return asdict(card_of(user, result))


@assistant_router.post("/pick", response={200: AssistantCardOut, 400: None}, auth=django_auth)
def pick(request: HttpRequest, response: HttpResponse, payload: AssistantPickIn) -> HttpResponse | dict[str, object]:
    user = request_user(request)
    data = PickInput(
        query=payload.query,
        param=payload.param,
        id_text=str(payload.id),
        rest=json.dumps(payload.rest, ensure_ascii=False),
        want=payload.want,
        chart_kind=payload.chart_kind,
        chart_by=payload.chart_by,
    )
    try:
        result = pick_answer(user, data)
    except PickError:
        return _refused(400, [BAD_PICK])
    response["Cache-Control"] = "no-store"
    return asdict(card_of(user, result))


@assistant_router.post("/verify", response=AssistantVerifyOut, auth=django_auth)
def verify(request: HttpRequest, response: HttpResponse, payload: AssistantVerifyIn) -> dict[str, bool]:
    user = request_user(request)
    response["Cache-Control"] = "no-store"
    return {"ok": verify_answer(user, payload.question_id)}
