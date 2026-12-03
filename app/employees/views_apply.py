"""The public employee form: no login, reached only through the token in the link.

Spec: docs/superpowers/specs/2026-11-08-employee-self-form-design.md. The no-store and same-origin referrer headers are
set for every /apply/ response by employees.selfform.middleware.SelfFormHeadersMiddleware, not here.
The rules (the page, the submit, the draft) live in employees/services/apply_page.py; this module is the HTTP adapter.
"""

from typing import Any

from accounts import audit_context
from django.core.exceptions import SuspiciousOperation
from django.http import HttpRequest, HttpResponse, HttpResponseNotAllowed, JsonResponse, QueryDict
from django.shortcuts import render

from employees.models import SelfFormInvitation, SelfFormStatus
from employees.selfform import throttle
from employees.selfform.answers import MAX_BODY_BYTES, AnswerErrors
from employees.selfform.postform import answers_from_post
from employees.services import apply_page
from employees.services.apply_page import ApplyPage, SubmitOutcome

UNKNOWN_TOKEN_LIMIT = 20  # lookups of unknown tokens per IP ...
UNKNOWN_TOKEN_WINDOW = 600  # ... within this many seconds


def _page(request: HttpRequest, name: str, status: int = 200, **context: Any) -> HttpResponse:
    return render(request, f"employees/selfform/{name}", context, status=status)


def _unknown_token(request: HttpRequest) -> HttpResponse:
    """The answer for any token that is not a known invitation: 404, or 429 after too many tries from one IP.

    Every malformed or unknown path gets this same page, so no answer tells a guesser what the token looked like.
    """
    ip = audit_context.current_ip() or request.META.get("REMOTE_ADDR") or None
    if not throttle.allow(ip, "apply-unknown", limit=UNKNOWN_TOKEN_LIMIT, window_seconds=UNKNOWN_TOKEN_WINDOW):
        return _page(request, "not_found.html", status=429, too_many=True)
    return _page(request, "not_found.html", status=404)


def apply_not_found(request: HttpRequest, **_: Any) -> HttpResponse:
    """Any other path under /apply/ (a token with a slash, for example) gets the unknown-token answer."""
    return _unknown_token(request)


def _lookup(request: HttpRequest, token: str) -> SelfFormInvitation | HttpResponse:
    """The invitation for the token, or the unknown-token answer."""
    invitation = apply_page.lookup(token)
    if invitation is not None:
        return invitation
    return _unknown_token(request)


def _form_body_size(post: QueryDict) -> int:
    """Length of the posted text (names and values), files left out."""
    return sum(len(key) + len(value) for key, values in post.lists() for value in values)


def _page_context(page: ApplyPage, token: str) -> dict[str, Any]:
    """The keys the apply.html template reads."""
    return {
        "person_fields": page.person_fields,
        "education_rows": page.education_rows,
        "family_rows": page.family_rows,
        "contact_fields": page.contact_fields,
        "education_template": page.education_template,
        "family_template": page.family_template,
        "token": token,
        "notice": page.notice,
        "notice_digest": page.notice_digest,
        "hr_note": page.hr_note,
        "has_photo": page.has_photo,
        "errors": page.errors,
        "agreed_correct": page.agreed_correct,
        "consent": page.consent,
    }


def _form_page(
    request: HttpRequest,
    invitation: SelfFormInvitation,
    answers: dict[str, Any],
    errors: dict[str, list[str]],
    *,
    status: int,
    agreed: bool,
    consent: bool,
) -> HttpResponse:
    """The form filled with the given answers (stored or posted), with the errors next to their inputs."""
    page = apply_page.build_page(invitation, answers, errors, agreed=agreed, consent=consent)
    return _page(request, "apply.html", status=status, **_page_context(page, invitation.token))


def _submit_response(
    request: HttpRequest, invitation: SelfFormInvitation, outcome: SubmitOutcome, posted: dict[str, Any]
) -> HttpResponse:
    """The page for a submit outcome. A refused send shows the posted answers; an oversize body the stored ones."""
    if outcome.code == "done":
        return _page(request, "done.html")
    if outcome.code == "closed":
        return _page(request, "closed.html")
    if outcome.code == "too_large":
        return _form_page(
            request,
            invitation,
            apply_page.stored_answers(invitation),
            outcome.errors,
            status=413,
            agreed=outcome.agreed,
            consent=outcome.consent,
        )
    shown = apply_page.stored_answers(invitation) if outcome.code == "bad_size" else posted
    return _form_page(
        request,
        invitation,
        shown,
        outcome.errors,
        status=400,
        agreed=outcome.agreed,
        consent=outcome.consent,
    )


def _submit(request: HttpRequest, invitation: SelfFormInvitation) -> HttpResponse:
    try:
        # The first access parses the body; Django raises SuspiciousOperation when it has too many fields or is too big.
        body_size = _form_body_size(request.POST)
        upload = request.FILES.get("photo")
    except SuspiciousOperation:
        return _submit_response(request, invitation, apply_page.too_many_fields_outcome(), {})
    answers = answers_from_post(request.POST)
    # The digest of the consent text the person read. A form without one (an old page) skips that check.
    outcome = apply_page.submit(
        invitation,
        answers,
        photo=upload,
        agreed=bool(request.POST.get("agreed_correct")),
        consent=bool(request.POST.get("consent")),
        notice_digest=request.POST.get("notice_digest") or None,
        body_size=body_size,
    )
    return _submit_response(request, invitation, outcome, answers)


def apply_form(request: HttpRequest, token: str) -> HttpResponse:
    """GET: the form (with the stored answers and the HR note). POST: the final submit."""
    if request.method not in ("GET", "HEAD", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    found = _lookup(request, token)
    if isinstance(found, HttpResponse):
        return found
    if request.method == "POST" and found.status == SelfFormStatus.SUBMITTED:
        return _submit(request, found)  # a repeated send: _submit answers with the done page, not the closed one
    if apply_page.state_of(found) == "closed":
        return _page(request, "closed.html")
    if request.method == "POST":
        return _submit(request, found)
    return _form_page(request, found, apply_page.stored_answers(found), {}, status=200, agreed=False, consent=False)


def apply_draft(request: HttpRequest, token: str) -> HttpResponse:
    """POST only, JSON answers: saves what the employee has typed so far and keeps the form open."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    found = _lookup(request, token)
    if isinstance(found, HttpResponse):
        return found
    if apply_page.state_of(found) == "closed":
        return JsonResponse({"error": "closed"}, status=409)
    # The size is read from the header first, so an oversized body is not parsed.
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        return JsonResponse({"error": "bad_request"}, status=400)
    if length > MAX_BODY_BYTES:
        return JsonResponse({"error": "too_large"}, status=413)
    try:
        answers = answers_from_post(request.POST)
    except SuspiciousOperation:
        return JsonResponse({"error": "too_large"}, status=413)
    try:
        result = apply_page.save_draft_checked(found, answers)
    except AnswerErrors as exc:
        return JsonResponse({"errors": exc.errors}, status=400)
    if result == "closed":
        return JsonResponse({"error": "closed"}, status=409)
    return HttpResponse(status=204)
