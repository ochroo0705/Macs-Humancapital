"""The MCP token issue under /api/v1/admin-mcp: the choices of the issue form and the issue itself, as the React
admin screen reads them. The rules come from adminpanel.mcp and hr_mcp; this module reads the request and presents
the answer.

GET /admin-mcp/plan ({"in_plan": bool}: the tenant's AI plan includes the MCP connection), GET /admin-mcp/tokens/form
(the users a token can be issued to), POST /admin-mcp/tokens (JSON {user_id, name}: issue one token; 403 with code
"not_in_plan" while the plan does not include the MCP connection). The raw token appears in the issue answer once, and
that answer is Cache-Control no-store. It is never
logged, and the token list and the call log carry only its prefix. There is no delete route: a token is revoked from
the review list (adminpanel.review), which keeps its call log.

Every route needs a signed-in user (401 otherwise). A non-staff user is 403 "forbidden" on every route. A user who may
not view the MCP screens is 404 on every route. A refused issue (an invalid form) answers 200 with ok false and issues
nothing. The rights are checked by the services, never here.
"""

from adminpanel.mcp import check_issue_rights, ensure_can_view, issue_mcp_token, load_token_form
from django.http import HttpRequest, HttpResponse
from hr_mcp.plan import ai_connection_in_plan
from ninja import Router, Schema
from ninja.security import django_auth

from api.errors import ApiError
from api.popups import service_errors, staff_user

admin_mcp_router = Router(tags=["admin-mcp"])
NOT_IN_PLAN = "Таны багцад AI холболт багтаагүй."  # the plan does not include the MCP connection


class McpUserChoiceOut(Schema):
    value: str
    label: str


class McpTokenFormOut(Schema):
    users: list[McpUserChoiceOut]  # the active users the token may be issued to, by username
    can_add: bool


class McpPlanOut(Schema):
    in_plan: bool  # the tenant's AI plan includes the MCP connection (a display gate; the gateway is the lock)


class McpTokenIn(Schema):
    user_id: int
    name: str


class McpIssuedOut(Schema):
    ok: bool
    field_errors: dict[str, list[str]]
    form_errors: list[str]
    token: str | None  # the raw token, once; None when refused
    prefix: str | None  # the token's first characters, as the lists show it
    id: int | None


@admin_mcp_router.get("/tokens/form", response=McpTokenFormOut, auth=django_auth)
def token_form(request: HttpRequest, response: HttpResponse) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        form = load_token_form(user)
    response["Cache-Control"] = "no-store"
    return form


@admin_mcp_router.get("/plan", response=McpPlanOut, auth=django_auth)
def token_plan(request: HttpRequest) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        ensure_can_view(user)
    return {"in_plan": ai_connection_in_plan()}


@admin_mcp_router.post("/tokens", response=McpIssuedOut, auth=django_auth)
def token_issue(request: HttpRequest, response: HttpResponse, payload: McpTokenIn) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    response["Cache-Control"] = "no-store"  # the answer carries the one-time raw token
    with service_errors():
        check_issue_rights(user)  # the rights first: a user who may not issue gets 404 or 403, as before
    if not ai_connection_in_plan():
        raise ApiError(403, [NOT_IN_PLAN], code="not_in_plan")
    with service_errors():
        return issue_mcp_token(user, payload.user_id, payload.name)
