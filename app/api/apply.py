"""The public employee form as the React page calls it, with no login: /api/v1/apply/{token}.

- GET /apply/{token}: the form's state and, when it is open, the page (the fields with their answers_path, the stored
  answers, the HR note and the errors). A closed link answers state "closed" with no page.
- POST /apply/{token}/draft (JSON `answers`): saves what the employee has typed; 204.
- POST /apply/{token}/submit (multipart: `answers` JSON text, `agreed_correct`, `consent`, `notice_digest`, optional
  `photo`): the final send. Answers done, closed, or a refusal that keeps the draft and shows the page again.

The token in the link is the only key, so the routes say auth=None and need no CSRF token. An unknown or malformed
token answers 404 (code not_found); after too many unknown lookups from one IP, 429 (code too_many), the same counter
as the Django page (employees.views_apply). The rules are employees.services.apply_page; this module is the HTTP
adapter. The no-store and same-origin Referrer-Policy headers come from employees.selfform.middleware.
Spec: docs/superpowers/specs/2026-11-08-employee-self-form-design.md.
"""

import json
import re
from typing import Any

from accounts import audit_context
from django.core.exceptions import SuspiciousOperation
from django.http import HttpRequest, HttpResponse, JsonResponse
from employees.models import SelfFormInvitation, SelfFormStatus
from employees.selfform import throttle
from employees.selfform.answers import MAX_BODY_BYTES, MSG_BODY_TOO_LARGE, MSG_SHAPE, AnswerErrors
from employees.selfform.postform import EDU_PREFIX, FAM_PREFIX
from employees.services import apply_page
from employees.services.apply_page import MSG_TOO_MANY_FIELDS, ApplyField, ApplyPage, ApplyRow
from employees.views_apply import UNKNOWN_TOKEN_LIMIT, UNKNOWN_TOKEN_WINDOW
from ninja import File, Form, Router, Schema
from ninja.files import UploadedFile

from api.errors import ApiError

apply_router = Router(tags=["apply"])

_NOT_FOUND = "Холбоос олдсонгүй"  # the title of the Django page for an unknown link
_TOO_MANY = "Хэт олон оролдлого хийлээ"  # the title of the Django page after too many tries
_TRY_LATER = "Хэсэг хугацааны дараа дахин оролдоно уу."
_CLOSED = "closed"
_DRAFT_BAD_REQUEST = "bad_request"
_THROTTLE_BUCKET = "apply-unknown"  # the same bucket as the Django page, so both count one guesser together

# The answers path of an input's name: person-x -> person.x, edu-2-x -> education.2.x (and the same for fam/contact).
_PATH_BY_PREFIX = {"person": "person", "contact": "contact", EDU_PREFIX: "education", FAM_PREFIX: "family"}
# An error path that belongs to one input; anything else is a whole-form message.
_INPUT_PATH = re.compile(r"(?:person|contact)\.\w+|(?:education|family)\.\d+\.\w+")


class ApplyChoiceOut(Schema):
    value: str
    label: str


class ApplyFieldOut(Schema):
    name: str  # the HTML name of the input, as the Django page names it (person-register_no)
    answers_path: str  # the path React posts the answer by (person.register_no, education.0.org_name)
    label: str
    required: bool
    input_type: str  # text | date | email
    value: str  # the stored or posted value as text
    max_length: int | None
    choices: list[ApplyChoiceOut] | None  # a select's options, blank entry first; null for a plain input
    errors: list[str]


class ApplyRowOut(Schema):
    index: int | str  # the row's index; "__i__" on the template row
    fields: list[ApplyFieldOut]


class ApplyPageOut(Schema):
    person_fields: list[ApplyFieldOut]
    education_rows: list[ApplyRowOut]
    family_rows: list[ApplyRowOut]
    contact_fields: list[ApplyFieldOut]
    education_template: ApplyRowOut  # a blank row to clone for "add a row"; its paths carry "__i__"
    family_template: ApplyRowOut
    notice: str  # the consent text the person reads before sending
    notice_digest: str  # the digest of that text, to send back with the submit
    hr_note: str  # the note HR wrote when it sent the form back; "" when none
    has_photo: bool
    errors: list[str]  # whole-form messages (the "check the fields" line first when a field is wrong)
    agreed_correct: bool
    consent: bool
    max_education: int
    max_family: int


class ApplyOut(Schema):
    state: str  # "open" or "closed"
    page: ApplyPageOut | None  # only when open


class ApplySubmitOut(Schema):
    state: str  # "done", "closed" or "open" (a refusal, with ok false)
    ok: bool | None = None  # only on a refusal
    errors: dict[str, list[str]] | None = None  # a refusal: messages by answers_path
    whole: list[str] | None = None  # a refusal: messages that belong to no one field
    page: ApplyPageOut | None = None  # a refusal: the form again, with the posted answers


class ApplyAnswersIn(Schema):
    answers: dict[str, Any]  # the answers as the form keeps them: person, education, family, contact


# The draft body is read by hand (its size is checked before it is parsed), so the schema is given to the docs here.
_DRAFT_BODY_SCHEMA = {
    "required": True,
    "content": {"application/json": {"schema": ApplyAnswersIn.model_json_schema()}},
}


def _answers_path(name: str) -> str:
    head, *rest = name.split("-", 2)
    return ".".join([_PATH_BY_PREFIX[head], *rest])


def _field_out(field: ApplyField) -> dict[str, Any]:
    choices = None if field.choices is None else [{"value": value, "label": label} for value, label in field.choices]
    return {
        "name": field.name,
        "answers_path": _answers_path(field.name),
        "label": field.label,
        "required": field.required,
        "input_type": field.input_type,
        "value": field.value,
        "max_length": field.max_length,
        "choices": choices,
        "errors": field.errors,
    }


def _row_out(row: ApplyRow) -> dict[str, Any]:
    return {"index": row.index, "fields": [_field_out(field) for field in row.fields]}


def _page_out(page: ApplyPage) -> dict[str, Any]:
    return {
        "person_fields": [_field_out(field) for field in page.person_fields],
        "education_rows": [_row_out(row) for row in page.education_rows],
        "family_rows": [_row_out(row) for row in page.family_rows],
        "contact_fields": [_field_out(field) for field in page.contact_fields],
        "education_template": _row_out(page.education_template),
        "family_template": _row_out(page.family_template),
        "notice": page.notice,
        "notice_digest": page.notice_digest,
        "hr_note": page.hr_note,
        "has_photo": page.has_photo,
        "errors": page.errors,
        "agreed_correct": page.agreed_correct,
        "consent": page.consent,
        "max_education": page.max_education,
        "max_family": page.max_family,
    }


def _unknown_token(request: HttpRequest) -> ApiError:
    """The answer for a token that is not a known invitation: 429 after too many tries from one IP, else 404."""
    ip = audit_context.current_ip() or request.META.get("REMOTE_ADDR") or None
    if not throttle.allow(ip, _THROTTLE_BUCKET, limit=UNKNOWN_TOKEN_LIMIT, window_seconds=UNKNOWN_TOKEN_WINDOW):
        return ApiError(429, [_TOO_MANY, _TRY_LATER], code="too_many")
    return ApiError(404, [_NOT_FOUND], code="not_found")


def _invitation(request: HttpRequest, token: str) -> SelfFormInvitation:
    invitation = apply_page.lookup(token)
    if invitation is None:
        raise _unknown_token(request)
    return invitation


def _too_large(message: str) -> JsonResponse:
    return JsonResponse({"code": "too_large", "detail": message}, status=413)


def _split_errors(errors: dict[str, list[str]]) -> tuple[dict[str, list[str]], list[str]]:
    """The messages by answers_path of one input, and the messages that belong to the whole form."""
    by_path: dict[str, list[str]] = {}
    whole: list[str] = []
    for path, messages in errors.items():
        if _INPUT_PATH.fullmatch(path):
            by_path[path] = [str(message) for message in messages]
        else:
            whole.extend(str(message) for message in messages)
    return by_path, whole


@apply_router.get("/{token}", auth=None, response=ApplyOut)
def apply_get(request: HttpRequest, token: str) -> dict[str, Any]:
    """The form for this link: open with its page (the stored answers and the HR note), or closed with no page.
    404 (not_found) for an unknown token, 429 (too_many) after too many unknown lookups from one IP."""
    invitation = _invitation(request, token)
    if apply_page.state_of(invitation) == "closed":
        return {"state": _CLOSED, "page": None}
    page = apply_page.build_page(invitation, apply_page.stored_answers(invitation), {}, agreed=False, consent=False)
    return {"state": "open", "page": _page_out(page)}


@apply_router.post("/{token}/draft", auth=None, openapi_extra={"requestBody": _DRAFT_BODY_SCHEMA})
def apply_draft(request: HttpRequest, token: str) -> HttpResponse:
    """Save what the employee has typed so far (JSON `answers`); 204 when saved. 409 (closed) when the link is closed,
    413 (too_large) when the body is over the cap (checked from Content-Length before it is read), 400 with
    `errors` by answers_path for a refused list or value, and 400 for a body that is not the JSON shape."""
    invitation = _invitation(request, token)
    if apply_page.state_of(invitation) == "closed":
        return JsonResponse({"code": _CLOSED}, status=409)
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        return JsonResponse({"code": _DRAFT_BAD_REQUEST}, status=400)
    if length > MAX_BODY_BYTES:
        return JsonResponse({"code": "too_large"}, status=413)
    try:
        raw = request.body
    except SuspiciousOperation:  # Django refuses a body it will not read at all
        return JsonResponse({"code": "too_large"}, status=413)
    if len(raw) > MAX_BODY_BYTES:
        return JsonResponse({"code": "too_large"}, status=413)
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):  # a deeply nested body is refused, not a server error
        return JsonResponse({"code": _DRAFT_BAD_REQUEST}, status=400)
    answers = body.get("answers") if isinstance(body, dict) else None
    if not isinstance(answers, dict):
        return JsonResponse({"errors": {"answers": [MSG_SHAPE]}}, status=400)
    try:
        result = apply_page.save_draft_checked(invitation, answers)
    except AnswerErrors as exc:
        return JsonResponse({"errors": exc.errors}, status=400)
    if result == _CLOSED:
        return JsonResponse({"code": _CLOSED}, status=409)
    return HttpResponse(status=204)


@apply_router.post("/{token}/submit", auth=None, response=ApplySubmitOut)
def apply_submit(
    request: HttpRequest,
    token: str,
    answers: Form[str],
    agreed_correct: Form[str] = "",
    consent: Form[str] = "",
    notice_digest: Form[str] = "",
    photo: File[UploadedFile | None] = None,
) -> HttpResponse:
    """The final send (multipart). done, closed, or a refusal (state open, ok false, errors by answers_path, whole
    messages, and the page again with the posted answers; the draft is kept). 413 (too_large) when the posted text is
    over the cap, or when the request had too many fields. A refused photo gives its line and stores nothing."""
    invitation = _invitation(request, token)
    if invitation.status != SelfFormStatus.SUBMITTED and apply_page.state_of(invitation) == "closed":
        return JsonResponse({"state": _CLOSED})
    body_size = sum(len(key) + len(value) for key, values in request.POST.lists() for value in values)
    if body_size > MAX_BODY_BYTES:
        return _too_large(MSG_BODY_TOO_LARGE)
    try:
        posted = json.loads(answers)
    except (ValueError, RecursionError):  # a deeply nested text is refused, not a server error
        posted = None
    if not isinstance(posted, dict):
        return JsonResponse({"errors": {"answers": [MSG_SHAPE]}}, status=400)
    outcome = apply_page.submit(
        invitation,
        posted,
        photo=photo,
        agreed=bool(agreed_correct),
        consent=bool(consent),
        notice_digest=notice_digest or None,
        body_size=body_size,
    )
    if outcome.code == "done":
        return JsonResponse({"state": "done"})
    if outcome.code == "closed":
        return JsonResponse({"state": _CLOSED})
    if outcome.code == "bad_size":
        return _too_large(MSG_BODY_TOO_LARGE)
    if outcome.code == "too_large":
        return _too_large(MSG_TOO_MANY_FIELDS)
    by_path, _ = _split_errors(outcome.errors)
    page = apply_page.build_page(invitation, posted, outcome.errors, agreed=outcome.agreed, consent=outcome.consent)
    # The whole-form lines are the page's own list, so the line that says to check the fields (added by build_page
    # when an input has an error, as Django shows it) reaches the client in `whole` as well as in page.errors.
    return JsonResponse(
        {"state": "open", "ok": False, "errors": by_path, "whole": list(page.errors), "page": _page_out(page)}
    )


@apply_router.api_operation(
    ["GET", "POST", "PUT", "PATCH", "DELETE"], "/{path:rest}", auth=None, include_in_schema=False
)
def apply_unknown(request: HttpRequest, rest: str) -> HttpResponse:
    """Any other path under /api/v1/apply/ (extra segments, an encoded slash, a token with a newline) gets the same
    not_found answer as an unknown token, and counts against the same throttle as the Django page. Registered last, so
    the token routes above match first. Not in the schema."""
    raise _unknown_token(request)
