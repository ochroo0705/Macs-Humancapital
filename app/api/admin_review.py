"""The review lists' API under /api/v1/admin-review: the assistant's questions and corrections, the verified-query
queue, saved tables, the MCP tokens and the MCP call log, as the React admin screens read them. The rules come from
adminpanel.review; this module reads the request and presents the answer.

GET /admin-review/{slug}?q=&page=&f.<name>=<value> (one page of a list; a filter is an f. query parameter),
POST /admin-review/{slug}/actions (JSON {action, ids}: a row action on explicit ids, at most 200),
POST /admin-review/{slug}/export (JSON {ids}: the rows as a file, Cache-Control no-store).

Every route needs a signed-in user (401 otherwise). A non-staff user is 403 "forbidden" on every route (the Django
admin site's own gate). A list the user may not view is 404; a row action the user has no right to is 403 "forbidden";
ids that are empty or over 200 are 422. The rights are checked by the services, never here.
"""

from adminpanel.fields import Kind
from adminpanel.review import export_action, review_list, run_action
from django.http import HttpRequest, HttpResponse
from ninja import Router, Schema
from ninja.security import django_auth

from api.popups import service_errors, staff_user

admin_review_router = Router(tags=["admin-review"])


class ReviewColumnOut(Schema):
    name: str
    label: str
    kind: Kind


class ReviewChoiceOut(Schema):
    value: str
    label: str


class ReviewFilterOut(Schema):
    name: str
    label: str
    choices: list[ReviewChoiceOut]


class ReviewRowOut(Schema):
    id: int
    cells: list[str]
    flags: list[str]  # machine-readable marks: name, salary, inactive, revoked


class ReviewActionOut(Schema):
    name: str
    label: str
    confirm: str  # the question asked first; "" for none


class ReviewListOut(Schema):
    slug: str
    label: str
    columns: list[ReviewColumnOut]
    filters: list[ReviewFilterOut]
    rows: list[ReviewRowOut]
    page: int
    pages: int
    total: int
    q: str  # the search text, trimmed
    filter_values: dict[str, str]  # the filters applied, by name
    actions: list[ReviewActionOut]  # only the actions the user holds the right for
    can_add: bool


class ReviewActionIn(Schema):
    action: str
    ids: list[int]


class ReviewActionResultOut(Schema):
    done: int  # rows changed
    skipped: int  # rows left alone, one reason each in refused
    refused: list[str]


class ReviewExportIn(Schema):
    ids: list[int]


def _filter_values(request: HttpRequest) -> dict[str, str]:
    """The f.<name>=<value> query parameters, by name (the last value of a repeated one)."""
    return {key[2:]: value for key, value in request.GET.items() if key.startswith("f.")}


@admin_review_router.get("/{slug}", response=ReviewListOut, auth=django_auth)
def review_page(request: HttpRequest, slug: str, q: str = "", page: int = 1) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        return review_list(user, slug, q=q, filter_values=_filter_values(request), page=page)


@admin_review_router.post("/{slug}/actions", response=ReviewActionResultOut, auth=django_auth)
def review_action(request: HttpRequest, slug: str, payload: ReviewActionIn) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        return run_action(user, slug, payload.action, payload.ids)


@admin_review_router.post("/{slug}/export", auth=django_auth)
def review_export(request: HttpRequest, slug: str, payload: ReviewExportIn) -> HttpResponse:
    user = staff_user(request)
    with service_errors():
        name, body = export_action(user, slug, payload.ids)
    response = HttpResponse(body, content_type="application/json; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "no-store"  # the file carries people's questions and answers
    return response
