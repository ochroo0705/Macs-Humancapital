from django.conf import settings
from django.core.exceptions import SuspiciousOperation
from django.http import HttpRequest, HttpResponse
from employees.selfform.answers import MSG_BODY_TOO_LARGE
from ninja import NinjaAPI
from ninja.errors import AuthenticationError, HttpError, ValidationError
from ninja.security import django_auth

from api import checklists as _checklist_routes  # noqa: F401  (adds the checklist routes to checklists_router)
from api.admin_assistant import admin_assistant_router
from api.admin_checklists import admin_checklists_router
from api.admin_company import admin_company_router
from api.admin_mcp import admin_mcp_router
from api.admin_order_templates import admin_order_templates_router
from api.admin_panel import admin_panel_router
from api.admin_reference import admin_reference_router
from api.admin_review import admin_review_router
from api.admin_roles import admin_roles_router
from api.admin_users import admin_users_router
from api.apply import apply_router
from api.assistant import assistant_router
from api.assistant_workspace import saved_router, workspace_router
from api.attention import attention_router
from api.auth import auth_router
from api.company import company_router
from api.company_logo import company_logo_router
from api.employee import employee_router
from api.employee_photo import employee_photo_router
from api.employee_writes import employee_write_router
from api.errors import ApiError
from api.events import events_router
from api.hire import hire_router, selfform_router
from api.leave import leave_router
from api.leave_pages import leave_pages_router
from api.leave_requests import leave_requests_router
from api.leave_setup import leave_setup_router
from api.lists import list_router
from api.logs import log_router
from api.me import checklists_router, me_router
from api.meta import meta_router
from api.my_saved import my_saved_router
from api.nav import nav_router
from api.order_files import order_files_router
from api.order_register import order_register_router
from api.orders import orders_router
from api.palette import palette_router
from api.recruitment import recruitment_router
from api.reports import report_router
from api.reports_edit import edit_router
from api.selfforms import selfform_list_router
from api.slots import slot_router
from api.staff_import import staff_import_router
from api.today import today_router

# Closed by default: every operation needs a signed-in session unless it says `auth=None` itself.
# django_auth already enforces CSRF on unsafe methods, so csrf=True is not set (deprecated in ninja 1.4.3).
api = NinjaAPI(
    title="MACS Human Capital API",
    version="1",
    urls_namespace="api",
    docs_url=None,
    auth=django_auth,
)


def _error_response(
    request: HttpRequest,
    status: int,
    form_errors: list[str],
    field_errors: dict[str, list[str]] | None = None,
    code: str = "",
) -> HttpResponse:
    body: dict[str, object] = {"field_errors": field_errors or {}, "form_errors": form_errors}
    if code:
        body["code"] = code
    return api.create_response(request, body, status=status)


@api.exception_handler(ApiError)
def api_error_handler(request: HttpRequest, exc: ApiError) -> HttpResponse:
    return _error_response(request, exc.status, exc.form_errors, exc.field_errors, exc.code)


@api.exception_handler(ValidationError)
def validation_error_handler(request: HttpRequest, exc: ValidationError) -> HttpResponse:
    field_errors: dict[str, list[str]] = {}
    for error in exc.errors:
        loc = error.get("loc") or ()
        name = str(loc[-1]) if loc else ""
        field_errors.setdefault(name, []).append(str(error.get("msg", "")))
    return _error_response(request, 400, [], field_errors)


@api.exception_handler(AuthenticationError)
def authentication_error_handler(request: HttpRequest, exc: AuthenticationError) -> HttpResponse:
    return _error_response(request, 401, ["Нэвтрэх шаардлагатай."], code="not_authenticated")


@api.exception_handler(SuspiciousOperation)
def suspicious_operation_handler(request: HttpRequest, exc: SuspiciousOperation) -> HttpResponse:
    """A request Django refuses before the view (over the body cap, or over 1000 fields), on the public form's API:
    the JSON 413 of the form, not Django's HTML 400. Every other path keeps Django's own answer (re-raised)."""
    if not request.path_info.startswith("/api/v1/apply/"):
        raise exc
    return api.create_response(request, {"code": "too_large", "detail": MSG_BODY_TOO_LARGE}, status=413)


# The text ninja's APIKeyCookie (django_auth) raises when the CSRF token is missing or stale (ninja/security/apikey.py).
NINJA_CSRF_FAILED = "CSRF check Failed"


@api.exception_handler(HttpError)
def http_error_handler(request: HttpRequest, exc: HttpError) -> HttpResponse:
    # The React client refetches its token and retries once on this code (web/src/api/mutate.ts).
    is_csrf = exc.status_code == 403 and str(exc.message) == NINJA_CSRF_FAILED
    return _error_response(request, exc.status_code, [str(exc.message)], code="csrf_failed" if is_csrf else "")


api.add_router("/auth/", auth_router)
api.add_router("/meta", meta_router)
api.add_router("/nav", nav_router)
api.add_router("/today", today_router)
api.add_router("/attention", attention_router)
api.add_router("/me/saved", my_saved_router)  # before /me: the /me routes must not swallow it
api.add_router("/me", me_router)
api.add_router("/checklists", checklists_router)
api.add_router("/employees", hire_router)  # before employee_router: /employees/new is not a pk
api.add_router("/selfforms", selfform_router)
api.add_router("/selfforms", selfform_list_router)
api.add_router("/apply", apply_router)  # the public employee form: no login, the token in the path is the key
api.add_router("/employees", employee_router)
api.add_router("/employees", employee_photo_router)
api.add_router("/employees", employee_write_router)
api.add_router("/employees", events_router)
api.add_router("/employees", orders_router)
api.add_router("/employees", order_files_router)
api.add_router("/orders", order_register_router)
api.add_router("/logs", log_router)
api.add_router("/company", company_logo_router)  # the logo: open on purpose, before the login-only figures page
api.add_router("/company", company_router)
api.add_router("/slots", slot_router)
api.add_router("/recruitment", recruitment_router)
api.add_router("/reports", edit_router)  # before /reports/{key}: "cell", "row-cell" and "correct" are not report keys
api.add_router("/reports", report_router)
api.add_router("/leave/requests", leave_requests_router)  # before /leave: "requests" must not be read as a leave id
api.add_router("/leave", leave_pages_router)  # before /leave: "balances" and "calendar" must not be read as a leave id
api.add_router("/leave", leave_setup_router)  # before /leave: "holidays" and "settings" must not be read as a leave id
api.add_router("/leave", leave_router)
api.add_router("/lists", list_router)
api.add_router("/admin-panel", admin_panel_router)
api.add_router("/admin-review", admin_review_router)
api.add_router("/admin-assistant", admin_assistant_router)
api.add_router("/admin-mcp", admin_mcp_router)
api.add_router("/admin-roles", admin_roles_router)
api.add_router("/admin-checklists", admin_checklists_router)
api.add_router("/admin-reference", admin_reference_router)
api.add_router("/admin-users", admin_users_router)
api.add_router("/admin-company", admin_company_router)
api.add_router("/admin-order-templates", admin_order_templates_router)
api.add_router("/staff-import", staff_import_router)
api.add_router("/palette", palette_router)
api.add_router("/assistant", assistant_router)
api.add_router("/assistant/workspace", workspace_router)
api.add_router("/assistant/saved", saved_router)

if "welcome" in settings.INSTALLED_APPS:
    from welcome.api import welcome_router  # imports welcome.models, which needs the app installed

    api.add_router("/welcome", welcome_router)
