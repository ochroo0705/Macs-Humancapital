"""Every API route states who may call it (the route-rights guard of the React API, /api/v1).

Successor to test_view_permissions.py: the Django views (and their URL names) are going, so the rights are guarded on
the routes that stay: the django-ninja operations of api.main.api.

ROUTE_RIGHTS maps (METHOD, path as registered under /api/v1) to the right the route needs. The value is one of:

- "public"  : no login. The router says `auth=None` (auth.py csrf and login, meta.py, company_logo.py,
              apply.py token routes, welcome demo requests). Its own test is test_public_routes_are_not_refused.
- "login"   : a signed-in session is needed (django_auth, the closed-by-default rule in api/main.py). Any further
              check is per object (own record, visible employee, owner of a task, ...) and is made in the handler or
              its service. Those object rules are NOT proven generically here; see NOT_PROVEN.
- "staff"   : the user must be is_staff. Routers call `staff_user` (popups.py), or the admin-panel gate
              (admin_panel.py admin_home, adminpanel/rights.py). Used by the admin-* routers.
- a codename rule: "app.codename" for one right, "a+b" when ALL are needed, "a|b" when ONE of them is enough.
  Each name is checked by the router or its access helper, as cited in the comment above its group. The helper
  definitions are in app/employees/access.py, app/leave/access.py, app/recruitment/services/visibility.py,
  app/assistant/ws_gate.py, app/reports/registry.py, app/adminpanel/*.py.

Where each value came from (each group below carries the same citation):
- the router's own code (`auth=None`, `staff_user(request)`, `if not user.has_perm(...)`, `access.can_manage(user)`,
  `_manager(request)`, `_recorder(request)`, `_visible_...`, `visibility.can_manage`, `_report_for`, `_picking_report`);
- where the check sits in a service the router calls (order documents, event types, staff-import map steps, the
  salary and job corrections), the rule the old Django view test stated in EXPECTED (test_view_permissions.py),
  which was checked against the view code. Those routes are marked in NOT_PROVEN when a probe cannot show the gate.

NOT_PROVEN lists the routes whose right this file does not prove with a generic probe, each with a one-line reason
(object looked up before the gate, a switch or role that answers 404, a per-model right inside a service, or a
right that depends on the object). A NOT_PROVEN route still appears in ROUTE_RIGHTS and in the anonymous test.

Probe statuses (pinned here, checked by the tests):
- anonymous caller on a non-public route: 401 (api/main.py AuthenticationError handler, code not_authenticated);
- signed-in user who lacks the codename, or is not staff: 403 (ApiError 403 "forbidden" or HttpError 403);
- user who holds the codenames (or is staff): any status except 401, 403 and 5xx. A probe uses a missing id (the
  object is not there), so a 404 or 400/422 means the request got past the gate.

The old test_view_permissions.py scenarios with no API counterpart (Django-only pages) are listed in the stage
report, not here.
"""

from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from typing import Any
from uuid import UUID

import pytest
from accounts.models import User
from api.main import api
from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import Permission
from django.db import transaction
from django.test import Client
from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart
from reports.registry import REPORTS

PUBLIC = "public"
LOGIN = "login"
STAFF = "staff"

# --- codename rules (the names the routers and their helpers check) ---
VIEW_EMP = "macs.view_employees"
MANAGE_EMP = "macs.manage_employees"
VIEW_SALARY = "macs.view_salary"
MANAGE_SALARY = "macs.manage_salary+macs.view_salary"  # access.can_manage_salary: both
MANAGE_EMP_OR_SALARY = "macs.manage_employees|macs.manage_salary"  # employee_writes._require_a_right
VIEW_PERSONAL = "macs.view_personal"
ATTACH_ORDER = "accounts.attach_order_files+macs.manage_employees"  # access.can_attach_order_files
SIGN_ORDER = "accounts.sign_orders+macs.view_salary"  # access.can_sign_orders + signing_needs_salary_right
EVENT_RIGHT = "macs.manage_employees|macs.manage_salary"  # access.can_record_event: type decides
RECRUIT = "recruitment.manage_recruitment"  # recruitment/services/visibility.py PERMISSION
REPORT_VIEW = "reports.view_reports"  # reports/registry.py can_open (plus each report's `needs`)
REPORT_EXPORT = "reports.view_reports+accounts.export_lists"  # reports.py EXPORT_PERM
REPORT_CHECKLIST = "reports.view_reports+macs.manage_employees"  # checklists access.can_start (old EXPECTED)
LEAVE_VIEW = "leave.view_leave"  # leave/access.py can_view
LEAVE_RECORD = "leave.record_leave+leave.view_leave"  # leave/access.py can_record
LEAVE_SETTINGS = "leave.manage_leave_settings"  # leave/access.py can_manage_settings
LEAVE_OWN_REQUEST = "leave.request_own_leave"  # leave_requests.py _requester
LISTS = "lists.manage_lists"  # lists.py _manager
SLOTS = "employees.manage_position_slots"  # slots.py _manager
AUDIT = "accounts.view_audit"  # logs.py system log
EXPORT = "accounts.export_lists"  # page_rules.tabs_for export
ASSISTANT = "assistant.use_assistant"  # assistant/ws_gate.py USE_PERMISSION (the gate answers 404 when closed)

# (METHOD, path under /api/v1) -> right. Sorted by router file; the file name is in each group's comment.
ROUTE_RIGHTS: dict[tuple[str, str], str] = {
    # auth.py: csrf, login are auth=None; logout and password need a session
    ("GET", "/api/v1/auth/csrf"): PUBLIC,
    ("POST", "/api/v1/auth/login"): PUBLIC,
    ("POST", "/api/v1/auth/logout"): LOGIN,
    ("POST", "/api/v1/auth/password"): LOGIN,
    # meta.py (auth=None), nav.py, today.py, attention.py, my_saved.py, palette.py: login, rows by visibility
    ("GET", "/api/v1/meta"): PUBLIC,
    ("GET", "/api/v1/nav"): LOGIN,
    ("GET", "/api/v1/today"): LOGIN,
    ("GET", "/api/v1/today/away"): LOGIN,
    ("GET", "/api/v1/today/upcoming"): LOGIN,
    ("GET", "/api/v1/today/hires"): LOGIN,
    ("GET", "/api/v1/today/views"): LOGIN,
    ("GET", "/api/v1/attention"): LOGIN,
    ("POST", "/api/v1/attention/toggle"): LOGIN,
    ("GET", "/api/v1/attention/more"): LOGIN,
    ("GET", "/api/v1/me/saved"): LOGIN,
    ("GET", "/api/v1/palette"): LOGIN,
    ("GET", "/api/v1/company/logo"): PUBLIC,  # company_logo.py: auth=None on purpose
    # me.py: the requester's own data only
    ("GET", "/api/v1/me"): LOGIN,
    ("POST", "/api/v1/me/notice"): LOGIN,
    ("GET", "/api/v1/me/signature"): LOGIN,
    ("POST", "/api/v1/me/signature/delete"): LOGIN,
    ("POST", "/api/v1/me/requests/{pk}/withdraw"): LOGIN,  # request_service.withdraw_own: own request only
    # me.py (checklists_router) and checklists.py: owner or manager checks inside the service (404 when refused)
    ("POST", "/api/v1/checklists/tasks/{pk}/tick"): LOGIN,
    ("GET", "/api/v1/checklists/mine"): LOGIN,
    ("POST", "/api/v1/checklists/tasks/{pk}/untick"): LOGIN,
    ("POST", "/api/v1/checklists/{pk}/cancel"): LOGIN,
    ("POST", "/api/v1/checklists/employees/{employee_id}/start"): LOGIN,
    # hire.py (hire_router, selfform_router): _manager / access.can_manage
    ("GET", "/api/v1/employees/new"): MANAGE_EMP,
    ("POST", "/api/v1/employees"): MANAGE_EMP,
    ("GET", "/api/v1/employees/check-register"): MANAGE_EMP,  # hire.py _manager
    ("GET", "/api/v1/employees/districts"): MANAGE_EMP,  # hire.py _manager
    ("GET", "/api/v1/employees/order-suggest"): MANAGE_EMP,  # hire.py _manager
    ("POST", "/api/v1/selfforms/{pk}/send-back"): MANAGE_EMP,  # hire.py selfform_router: _manager
    ("POST", "/api/v1/selfforms/{pk}/reject"): MANAGE_EMP,  # hire.py selfform_router: _manager
    # selfforms.py (selfform_list_router): _manager on every route
    ("GET", "/api/v1/selfforms"): MANAGE_EMP,
    ("POST", "/api/v1/selfforms"): MANAGE_EMP,
    ("GET", "/api/v1/selfforms/{pk}"): MANAGE_EMP,
    ("POST", "/api/v1/selfforms/{pk}/extend"): MANAGE_EMP,
    ("POST", "/api/v1/selfforms/{pk}/revoke"): MANAGE_EMP,
    # apply.py: the token in the path is the key (auth=None on purpose); see test_public_routes_are_not_refused
    ("GET", "/api/v1/apply/{token}"): PUBLIC,
    ("POST", "/api/v1/apply/{token}/draft"): PUBLIC,
    ("POST", "/api/v1/apply/{token}/submit"): PUBLIC,
    # employee.py: head and work tab are visible-employee rows (login); salary and personal are view rights
    ("GET", "/api/v1/employees/{pk}"): LOGIN,
    ("GET", "/api/v1/employees/{pk}/reporting-line"): LOGIN,
    ("GET", "/api/v1/employees/{pk}/work"): LOGIN,
    ("GET", "/api/v1/employees/{pk}/salary"): VIEW_SALARY,  # employee.py: access.can_view_salary
    ("GET", "/api/v1/employees/{pk}/personal"): VIEW_PERSONAL,  # employee.py: can_view_personal (or own record)
    ("GET", "/api/v1/employees/{pk}/activity"): LOGIN,  # visible_activity filters by the user's rights
    ("GET", "/api/v1/employees/{pk}/photo"): LOGIN,  # employee_photo.py: can_view_employee_photo (visibility)
    # employee_writes.py: manage_employees or manage_salary for the page and save (_require_a_right)
    ("GET", "/api/v1/employees/{pk}/page-form"): MANAGE_EMP_OR_SALARY,
    ("POST", "/api/v1/employees/{pk}/save"): MANAGE_EMP_OR_SALARY,
    ("POST", "/api/v1/employees/{pk}/personal/sections/{section}"): LOGIN,  # manage+view or own; 403 inside
    ("GET", "/api/v1/employees/{pk}/profile-request"): LOGIN,  # _hr_personal or can_edit_own, 403 inside
    ("POST", "/api/v1/employees/{pk}/profile-request/approve"): MANAGE_EMP,  # _hr_personal (manage)
    ("POST", "/api/v1/employees/{pk}/profile-request/reject"): MANAGE_EMP,  # _hr_personal (manage)
    ("POST", "/api/v1/employees/{pk}/profile-request/withdraw"): LOGIN,  # can_edit_own: own record only
    # employee_writes.py personal rows: _require_personal (manage+view, or own kind tier); object rule
    ("GET", "/api/v1/employees/{pk}/personal/{kind}/form"): LOGIN,
    ("POST", "/api/v1/employees/{pk}/personal/{kind}"): LOGIN,
    ("POST", "/api/v1/employees/{pk}/personal/{kind}/{key}"): LOGIN,
    ("POST", "/api/v1/employees/{pk}/personal/{kind}/{key}/delete"): LOGIN,
    # employee_writes.py salary and job corrections: the service rules (old EXPECTED: set_salary, correct_salary,
    # correct_job)
    ("GET", "/api/v1/employees/{pk}/salary/set/form"): MANAGE_SALARY,
    ("POST", "/api/v1/employees/{pk}/salary/set"): MANAGE_SALARY,
    ("GET", "/api/v1/employees/{pk}/salary/{record_id}/correct/form"): MANAGE_SALARY,
    ("POST", "/api/v1/employees/{pk}/salary/{record_id}/correct"): MANAGE_SALARY,
    ("GET", "/api/v1/employees/{pk}/job/{record_id}/correct/form"): MANAGE_EMP,
    ("POST", "/api/v1/employees/{pk}/job/{record_id}/correct"): MANAGE_EMP,
    # employee_writes.py: note, setup toggle, login create are access.can_manage (403 inside)
    ("POST", "/api/v1/employees/{pk}/note"): MANAGE_EMP,
    ("POST", "/api/v1/employees/{pk}/setup/{key}"): MANAGE_EMP,
    ("POST", "/api/v1/employees/{pk}/login"): MANAGE_EMP,
    # events.py: the event type decides (access.can_record_event): manage, or manage_salary for a salary change
    ("POST", "/api/v1/employees/{pk}/events/{type}/form"): EVENT_RIGHT,
    ("POST", "/api/v1/employees/{pk}/events/{type}"): EVENT_RIGHT,
    ("GET", "/api/v1/employees/{pk}/events/{event_id}/cancel"): EVENT_RIGHT,
    ("POST", "/api/v1/employees/{pk}/events/{event_id}/cancel"): EVENT_RIGHT,
    # orders.py: order edit, cancel need manage; upload and attachment delete need the attach switch and manage;
    # sign needs the sign switch and the salary view (hire orders). Detail and history are visible-employee rows.
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/edit"): MANAGE_EMP,
    ("POST", "/api/v1/employees/{pk}/orders/{order_id}/edit"): MANAGE_EMP,
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/upload"): ATTACH_ORDER,
    ("POST", "/api/v1/employees/{pk}/orders/{order_id}/upload"): ATTACH_ORDER,
    ("POST", "/api/v1/employees/{pk}/orders/{order_id}/attachments/{attachment_id}/delete"): ATTACH_ORDER,
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/cancel"): MANAGE_EMP,
    ("POST", "/api/v1/employees/{pk}/orders/{order_id}/cancel"): MANAGE_EMP,
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/sign"): SIGN_ORDER,
    ("POST", "/api/v1/employees/{pk}/orders/{order_id}/sign"): SIGN_ORDER,
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/history"): LOGIN,
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/detail"): LOGIN,
    # order_files.py: the signed scan and the extra files of a hire show the salary (object right, OQ-080)
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/file"): LOGIN,
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/attachments/{attachment_id}"): LOGIN,
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/document"): MANAGE_EMP,  # order_files._document, manage right
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/document/pdf"): MANAGE_EMP,
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/signing-image"): LOGIN,
    # order_register.py: the register rows are visibility-scoped; print jobs need manage (_manage)
    ("GET", "/api/v1/orders/register"): LOGIN,
    ("GET", "/api/v1/orders/print"): LOGIN,
    ("POST", "/api/v1/orders/print/selected"): MANAGE_EMP,
    ("POST", "/api/v1/orders/print/start"): MANAGE_EMP,
    ("GET", "/api/v1/orders/print/{token}/status"): MANAGE_EMP,
    ("GET", "/api/v1/orders/print/{token}/file"): MANAGE_EMP,
    # logs.py: the employee log needs view_employees; the system log view_audit; exports add export_lists
    ("GET", "/api/v1/logs/employee"): VIEW_EMP,
    ("GET", "/api/v1/logs/system"): AUDIT,
    ("GET", "/api/v1/logs/employee/export"): f"{VIEW_EMP}+{EXPORT}",
    ("GET", "/api/v1/logs/system/export"): f"{AUDIT}+{EXPORT}",
    # company.py: the figures page needs view_employees; the logo is public (company_logo.py)
    ("GET", "/api/v1/company"): VIEW_EMP,
    # slots.py: _manager on every route
    ("GET", "/api/v1/slots"): SLOTS,
    ("POST", "/api/v1/slots"): SLOTS,
    ("GET", "/api/v1/slots/options"): SLOTS,
    ("POST", "/api/v1/slots/{pk}"): SLOTS,
    ("POST", "/api/v1/slots/{pk}/delete"): SLOTS,
    # recruitment.py: _manage (visibility.can_manage) on the manage routes; the rest are visible-object rows
    ("GET", "/api/v1/recruitment/vacancies"): LOGIN,
    ("POST", "/api/v1/recruitment/vacancies"): RECRUIT,
    ("GET", "/api/v1/recruitment/vacancies/options"): RECRUIT,
    ("GET", "/api/v1/recruitment/vacancies/slot-line"): RECRUIT,
    ("GET", "/api/v1/recruitment/vacancies/{pk}"): LOGIN,
    ("POST", "/api/v1/recruitment/vacancies/{pk}"): RECRUIT,  # _visible_vacancy (404) then _manage (403)
    ("GET", "/api/v1/recruitment/vacancies/{pk}/form"): RECRUIT,
    ("GET", "/api/v1/recruitment/candidates/{pk}"): LOGIN,
    ("GET", "/api/v1/recruitment/purge"): RECRUIT,
    ("POST", "/api/v1/recruitment/purge"): RECRUIT,
    ("POST", "/api/v1/recruitment/vacancies/{pk}/candidates"): RECRUIT,  # visible vacancy, then _manage
    ("POST", "/api/v1/recruitment/candidates/{pk}/move"): RECRUIT,  # visible candidate, then _manage
    ("POST", "/api/v1/recruitment/candidates/{pk}/reject"): RECRUIT,
    ("POST", "/api/v1/recruitment/candidates/{pk}/reopen"): RECRUIT,
    ("POST", "/api/v1/recruitment/candidates/{pk}/comment"): LOGIN,  # hiring managers may comment
    ("POST", "/api/v1/recruitment/candidates/{pk}/files"): RECRUIT,
    ("GET", "/api/v1/recruitment/files/{pk}"): LOGIN,  # private CV: visible candidate only
    ("POST", "/api/v1/recruitment/candidates/{pk}/convert"): RECRUIT,
    # reports_edit.py: the editors check the employee, field and edit rights in the view (404 or 403 inside)
    ("GET", "/api/v1/reports/cell/editor"): LOGIN,
    ("POST", "/api/v1/reports/cell"): LOGIN,
    ("GET", "/api/v1/reports/row-cell/editor"): LOGIN,
    ("POST", "/api/v1/reports/row-cell"): LOGIN,
    ("GET", "/api/v1/reports/correct/editor"): LOGIN,
    ("POST", "/api/v1/reports/cells"): LOGIN,  # every cell checked by bulk_edit; refused cells, no 403
    ("POST", "/api/v1/reports/correct"): LOGIN,
    # reports.py: catalogue and report rows need view_reports (registry.can_open also checks the report's needs)
    ("GET", "/api/v1/reports/catalogue"): REPORT_VIEW,
    ("GET", "/api/v1/reports/{key}"): REPORT_VIEW,  # _report_for -> registry.can_open
    ("GET", "/api/v1/reports/{key}/rows"): REPORT_VIEW,
    ("GET", "/api/v1/reports/{key}/cards"): REPORT_VIEW,
    ("GET", "/api/v1/reports/{key}/print"): REPORT_VIEW,
    ("GET", "/api/v1/reports/{key}/excel"): REPORT_EXPORT,  # _export_report: EXPORT_PERM
    ("POST", "/api/v1/reports/{key}/selected/excel"): REPORT_EXPORT,
    ("POST", "/api/v1/reports/{key}/selected/csv"): REPORT_EXPORT,
    ("POST", "/api/v1/reports/{key}/selected/print"): REPORT_VIEW,
    ("POST", "/api/v1/reports/{key}/selected/copy"): REPORT_VIEW,
    ("POST", "/api/v1/reports/{key}/selected/checklist/form"): REPORT_CHECKLIST,
    ("POST", "/api/v1/reports/{key}/selected/checklist"): REPORT_CHECKLIST,
    ("GET", "/api/v1/reports/{key}/columns"): REPORT_VIEW,
    ("GET", "/api/v1/reports/{key}/rules"): REPORT_VIEW,
    ("GET", "/api/v1/reports/{key}/format"): REPORT_VIEW,
    ("GET", "/api/v1/reports/{key}/views/new"): REPORT_VIEW,
    ("GET", "/api/v1/reports/views/{pk}"): REPORT_VIEW,  # saved view: author or manage_saved_views (object)
    ("POST", "/api/v1/reports/views/{pk}"): REPORT_VIEW,
    ("POST", "/api/v1/reports/{key}/views"): REPORT_VIEW,
    ("POST", "/api/v1/reports/views/{pk}/delete"): REPORT_VIEW,
    # leave: requests (leave_requests.py) and leave (leave.py, leave_pages.py, leave_setup.py)
    ("GET", "/api/v1/leave/requests"): LOGIN,  # the 'all' tab is refused inside the view (view_leave)
    ("POST", "/api/v1/leave/requests"): LEAVE_OWN_REQUEST,  # _requester: request_own_leave, own record
    ("GET", "/api/v1/leave/requests/options"): LEAVE_OWN_REQUEST,
    ("POST", "/api/v1/leave/requests/check"): LEAVE_OWN_REQUEST,
    ("GET", "/api/v1/leave/requests/{pk}"): LOGIN,  # detail_for: object (act on it or view the person)
    ("POST", "/api/v1/leave/requests/{pk}/approve"): LOGIN,  # _visible_request
    ("POST", "/api/v1/leave/requests/{pk}/reject"): LOGIN,  # _visible_request
    ("GET", "/api/v1/leave/balances"): LEAVE_VIEW,  # leave_pages.py _viewer
    ("GET", "/api/v1/leave/calendar"): LEAVE_VIEW,  # leave_pages.py _viewer
    ("GET", "/api/v1/leave/holidays"): LEAVE_SETTINGS,  # leave_setup.py _manager
    ("POST", "/api/v1/leave/holidays/add"): LEAVE_SETTINGS,
    ("POST", "/api/v1/leave/holidays/delete"): LEAVE_SETTINGS,
    ("POST", "/api/v1/leave/holidays/prefill"): LEAVE_SETTINGS,
    ("GET", "/api/v1/leave/settings"): LEAVE_SETTINGS,
    ("POST", "/api/v1/leave/settings/approval"): LEAVE_SETTINGS,
    ("POST", "/api/v1/leave/settings/auto"): LEAVE_SETTINGS,
    ("GET", "/api/v1/leave/settings/types/{pk}"): LEAVE_SETTINGS,
    ("POST", "/api/v1/leave/settings/types/{pk}"): LEAVE_SETTINGS,
    ("POST", "/api/v1/leave/settings/types"): LEAVE_SETTINGS,
    ("POST", "/api/v1/leave/settings/types/{pk}/delete"): LEAVE_SETTINGS,
    ("GET", "/api/v1/leave"): LEAVE_VIEW,  # leave.py leave_list: _viewer
    ("POST", "/api/v1/leave"): LEAVE_RECORD,  # leave.py _recorder (record and view)
    ("GET", "/api/v1/leave/options"): LEAVE_RECORD,
    ("POST", "/api/v1/leave/check"): LEAVE_RECORD,
    ("GET", "/api/v1/leave/{pk}"): LEAVE_RECORD,  # _recorder first, then _own_leave
    ("POST", "/api/v1/leave/{pk}"): LEAVE_RECORD,
    ("GET", "/api/v1/leave/{pk}/cancel"): LEAVE_RECORD,
    ("POST", "/api/v1/leave/{pk}/cancel"): LEAVE_RECORD,
    # lists.py: _manager on every route
    ("GET", "/api/v1/lists"): LISTS,
    ("GET", "/api/v1/lists/meaning"): LISTS,
    ("POST", "/api/v1/lists/meaning"): LISTS,
    ("GET", "/api/v1/lists/{slug}"): LISTS,
    ("POST", "/api/v1/lists/{slug}"): LISTS,
    ("GET", "/api/v1/lists/{slug}/form"): LISTS,
    ("POST", "/api/v1/lists/{slug}/quick"): LISTS,
    ("POST", "/api/v1/lists/{slug}/{pk}"): LISTS,
    ("POST", "/api/v1/lists/{slug}/{pk}/delete"): LISTS,
    # admin-*: staff_user (or the admin-panel is_staff gate); per-model rights inside the services (NOT_PROVEN)
    ("GET", "/api/v1/admin-panel"): STAFF,  # admin_panel.py admin_home: is_staff
    ("GET", "/api/v1/admin-panel/{slug}"): STAFF,  # adminpanel/rights.py: is_active and is_staff, then per model
    ("GET", "/api/v1/admin-panel/{slug}/form"): STAFF,
    ("POST", "/api/v1/admin-panel/{slug}"): STAFF,
    ("POST", "/api/v1/admin-panel/{slug}/{pk}"): STAFF,
    ("POST", "/api/v1/admin-panel/{slug}/{pk}/delete"): STAFF,
    ("GET", "/api/v1/admin-review/{slug}"): STAFF,  # admin_review.py staff_user
    ("POST", "/api/v1/admin-review/{slug}/actions"): STAFF,
    ("POST", "/api/v1/admin-review/{slug}/export"): STAFF,
    ("GET", "/api/v1/admin-assistant/settings"): STAFF,  # admin_assistant.py staff_user
    ("POST", "/api/v1/admin-assistant/settings"): STAFF,
    ("POST", "/api/v1/admin-assistant/settings/test"): STAFF,
    ("GET", "/api/v1/admin-assistant/examples/form"): STAFF,
    ("POST", "/api/v1/admin-assistant/examples/save"): STAFF,
    ("GET", "/api/v1/admin-mcp/plan"): STAFF,  # admin_mcp.py staff_user, then the token view right
    ("GET", "/api/v1/admin-mcp/tokens/form"): STAFF,  # admin_mcp.py staff_user
    ("POST", "/api/v1/admin-mcp/tokens"): STAFF,
    ("GET", "/api/v1/admin-roles"): STAFF,  # admin_roles.py staff_user
    ("POST", "/api/v1/admin-roles"): STAFF,
    ("GET", "/api/v1/admin-roles/form"): STAFF,
    ("POST", "/api/v1/admin-roles/{pk}"): STAFF,
    ("POST", "/api/v1/admin-roles/{pk}/delete"): STAFF,
    ("GET", "/api/v1/admin-checklists"): STAFF,  # admin_checklists.py staff_user
    ("POST", "/api/v1/admin-checklists"): STAFF,
    ("GET", "/api/v1/admin-checklists/form"): STAFF,
    ("POST", "/api/v1/admin-checklists/{pk}"): STAFF,
    ("POST", "/api/v1/admin-checklists/{pk}/delete"): STAFF,
    ("GET", "/api/v1/admin-reference/{kind}"): STAFF,  # admin_reference.py staff_user
    ("POST", "/api/v1/admin-reference/{kind}"): STAFF,
    ("POST", "/api/v1/admin-reference/{kind}/{pk}"): STAFF,
    ("POST", "/api/v1/admin-reference/{kind}/{pk}/delete"): STAFF,
    ("GET", "/api/v1/admin-users"): STAFF,  # admin_users.py staff_user
    ("POST", "/api/v1/admin-users"): STAFF,
    ("GET", "/api/v1/admin-users/form"): STAFF,
    ("POST", "/api/v1/admin-users/{pk}"): STAFF,
    ("POST", "/api/v1/admin-users/{pk}/password"): STAFF,
    ("POST", "/api/v1/admin-users/{pk}/delete"): STAFF,
    ("GET", "/api/v1/admin-company"): STAFF,  # admin_company.py _staff
    ("POST", "/api/v1/admin-company"): STAFF,
    ("GET", "/api/v1/admin-order-templates"): STAFF,  # admin_order_templates.py staff_user
    ("GET", "/api/v1/admin-order-templates/{pk}"): STAFF,
    ("POST", "/api/v1/admin-order-templates/{pk}/save"): STAFF,
    ("POST", "/api/v1/admin-order-templates/{pk}/reset"): STAFF,
    ("POST", "/api/v1/admin-order-templates/{pk}/upload"): STAFF,  # plus require_change(user, pk)
    ("POST", "/api/v1/admin-order-templates/{pk}/preview"): STAFF,
    ("GET", "/api/v1/admin-order-templates/{pk}/download"): STAFF,
    # staff_import.py: access.can_manage on the list, upload and template; the map and run steps refuse through
    # the service (PermissionDenied -> JSON refusal), as the old EXPECTED import rules state
    ("GET", "/api/v1/staff-import/recent"): MANAGE_EMP,
    ("POST", "/api/v1/staff-import/upload"): MANAGE_EMP,
    ("GET", "/api/v1/staff-import/template"): MANAGE_EMP,
    ("GET", "/api/v1/staff-import/{pk}/map"): MANAGE_EMP,
    ("POST", "/api/v1/staff-import/{pk}/map"): MANAGE_EMP,
    ("GET", "/api/v1/staff-import/{pk}/map/ai"): MANAGE_EMP,
    ("POST", "/api/v1/staff-import/{pk}/map/reread"): MANAGE_EMP,
    ("GET", "/api/v1/staff-import/{pk}/preview"): MANAGE_EMP,
    ("POST", "/api/v1/staff-import/{pk}/run"): MANAGE_EMP,
    ("GET", "/api/v1/staff-import/{pk}/result"): MANAGE_EMP,
    ("GET", "/api/v1/staff-import/{pk}/rejected"): MANAGE_EMP,
    # assistant.py: ask, pick, verify are login (the answer is limited to what the user may see)
    ("POST", "/api/v1/assistant/ask"): LOGIN,
    ("POST", "/api/v1/assistant/pick"): LOGIN,
    ("POST", "/api/v1/assistant/verify"): LOGIN,
    # assistant_workspace.py: the workspace gate (role right and switches; 404 when closed) on every route
    ("GET", "/api/v1/assistant/workspace"): ASSISTANT,
    ("GET", "/api/v1/assistant/workspace/tabs/{pk}"): ASSISTANT,
    ("GET", "/api/v1/assistant/workspace/tabs/{pk}/table"): ASSISTANT,
    ("GET", "/api/v1/assistant/workspace/tabs/{pk}/chart"): ASSISTANT,
    ("GET", "/api/v1/assistant/workspace/tabs/{pk}/excel"): ASSISTANT,
    ("GET", "/api/v1/assistant/workspace/tabs/{pk}/print"): ASSISTANT,
    ("GET", "/api/v1/assistant/workspace/tabs/{pk}/copy"): ASSISTANT,
    ("POST", "/api/v1/assistant/workspace/tabs"): ASSISTANT,
    ("POST", "/api/v1/assistant/workspace/tabs/from-question/{question_id}"): ASSISTANT,
    ("POST", "/api/v1/assistant/workspace/tabs/{pk}/rename"): ASSISTANT,
    ("POST", "/api/v1/assistant/workspace/tabs/{pk}/close"): ASSISTANT,
    ("POST", "/api/v1/assistant/workspace/tabs/{pk}/ask"): ASSISTANT,
    ("POST", "/api/v1/assistant/workspace/tabs/{pk}/undo"): ASSISTANT,
    ("POST", "/api/v1/assistant/workspace/tabs/{pk}/save"): ASSISTANT,
    ("GET", "/api/v1/assistant/saved"): ASSISTANT,
    ("GET", "/api/v1/assistant/saved/{pk}"): ASSISTANT,
    ("GET", "/api/v1/assistant/saved/{pk}/table"): ASSISTANT,
    ("GET", "/api/v1/assistant/saved/{pk}/excel"): ASSISTANT,
    ("GET", "/api/v1/assistant/saved/{pk}/print"): ASSISTANT,
    ("GET", "/api/v1/assistant/saved/{pk}/copy"): ASSISTANT,
    ("POST", "/api/v1/assistant/saved/{pk}/delete"): ASSISTANT,
    # welcome/api.py: open on purpose (only when the welcome app is installed; see _table())
    ("POST", "/api/v1/welcome/demo-requests"): PUBLIC,
}

# Routes whose right this file does not prove with a generic probe. Each has a one-line reason. The anonymous test
# still covers them. Growing this dict needs a deliberate edit here.
NOT_PROVEN: dict[tuple[str, str], str] = {
    ("GET", "/api/v1/admin-panel/{slug}"): (
        "an unknown slug answers 404 before the per-model rights (adminpanel service); a real slug is needed"
    ),
    ("GET", "/api/v1/admin-panel/{slug}/form"): (
        "an unknown slug answers 404 before the per-model rights (adminpanel service); a real slug is needed"
    ),
    ("GET", "/api/v1/assistant/saved"): "the workspace gate answers 404 when closed (role right and switches), not 403",
    ("GET", "/api/v1/assistant/saved/{pk}"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("GET", "/api/v1/assistant/saved/{pk}/copy"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("GET", "/api/v1/assistant/saved/{pk}/excel"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("GET", "/api/v1/assistant/saved/{pk}/print"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("GET", "/api/v1/assistant/saved/{pk}/table"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("GET", "/api/v1/assistant/workspace"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("GET", "/api/v1/assistant/workspace/tabs/{pk}"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("GET", "/api/v1/assistant/workspace/tabs/{pk}/chart"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("GET", "/api/v1/assistant/workspace/tabs/{pk}/copy"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("GET", "/api/v1/assistant/workspace/tabs/{pk}/excel"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("GET", "/api/v1/assistant/workspace/tabs/{pk}/print"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("GET", "/api/v1/assistant/workspace/tabs/{pk}/table"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("GET", "/api/v1/employees/{pk}/events/{event_id}/cancel"): (
        "the event type decides the right, and the employee is looked up first: a missing id answers 404"
    ),
    ("GET", "/api/v1/employees/{pk}/job/{record_id}/correct/form"): (
        "the employee is looked up first, then the salary or job row: a missing id answers 404 before the gate"
    ),
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/cancel"): (
        "the order (or its attachment) is looked up first: a missing id answers 404 before the gate; a real "
        "order is needed"
    ),
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/document"): (
        "the order (or its attachment) is looked up first: a missing id answers 404 before the gate; a real "
        "order is needed"
    ),
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/document/pdf"): (
        "the order (or its attachment) is looked up first: a missing id answers 404 before the gate; a real "
        "order is needed"
    ),
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/edit"): (
        "the order (or its attachment) is looked up first: a missing id answers 404 before the gate; a real "
        "order is needed"
    ),
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/sign"): (
        "the order (or its attachment) is looked up first: a missing id answers 404 before the gate; a real "
        "order is needed"
    ),
    ("GET", "/api/v1/employees/{pk}/orders/{order_id}/upload"): (
        "the order (or its attachment) is looked up first: a missing id answers 404 before the gate; a real "
        "order is needed"
    ),
    ("GET", "/api/v1/employees/{pk}/page-form"): (
        "the employee is looked up in the visible scope first: a missing id answers 404 before the gate; a "
        "real employee is needed to see the 403"
    ),
    ("GET", "/api/v1/employees/{pk}/personal"): (
        "the employee is looked up first, and own-record access also passes (can_view_personal): a missing id "
        "answers 404"
    ),
    ("GET", "/api/v1/employees/{pk}/salary"): (
        "the employee is looked up in the visible scope first: a missing id answers 404 before the gate; a "
        "real employee is needed to see the 403"
    ),
    ("GET", "/api/v1/employees/{pk}/salary/set/form"): (
        "the employee is looked up first, then the salary or job row: a missing id answers 404 before the gate"
    ),
    ("GET", "/api/v1/employees/{pk}/salary/{record_id}/correct/form"): (
        "the employee is looked up first, then the salary or job row: a missing id answers 404 before the gate"
    ),
    ("GET", "/api/v1/recruitment/vacancies/{pk}/form"): (
        "the vacancy or candidate is looked up in the visible scope first: a missing id answers 404 before the gate"
    ),
    ("GET", "/api/v1/reports/views/{pk}"): (
        "the saved view is looked up first (author or manage_saved_views rule): a missing id answers 404 "
        "before the gate"
    ),
    ("POST", "/api/v1/admin-panel/{slug}"): (
        "an unknown slug answers 404 before the per-model rights (adminpanel service); a real slug is needed"
    ),
    ("POST", "/api/v1/admin-panel/{slug}/{pk}"): (
        "an unknown slug answers 404 before the per-model rights (adminpanel service); a real slug is needed"
    ),
    ("POST", "/api/v1/admin-panel/{slug}/{pk}/delete"): (
        "an unknown slug answers 404 before the per-model rights (adminpanel service); a real slug is needed"
    ),
    ("POST", "/api/v1/assistant/saved/{pk}/delete"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("POST", "/api/v1/assistant/workspace/tabs"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("POST", "/api/v1/assistant/workspace/tabs/from-question/{question_id}"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("POST", "/api/v1/assistant/workspace/tabs/{pk}/ask"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("POST", "/api/v1/assistant/workspace/tabs/{pk}/close"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("POST", "/api/v1/assistant/workspace/tabs/{pk}/rename"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("POST", "/api/v1/assistant/workspace/tabs/{pk}/save"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("POST", "/api/v1/assistant/workspace/tabs/{pk}/undo"): (
        "the workspace gate answers 404 when closed (role right and switches), not 403"
    ),
    ("POST", "/api/v1/employees/{pk}/events/{event_id}/cancel"): (
        "the event type decides the right, and the employee is looked up first: a missing id answers 404 "
        "before the gate"
    ),
    ("POST", "/api/v1/employees/{pk}/events/{type}"): (
        "the event type decides the right, and the employee is looked up first: a missing id answers 404 "
        "before the gate"
    ),
    ("POST", "/api/v1/employees/{pk}/events/{type}/form"): (
        "the event type decides the right, and the employee is looked up first: a missing id answers 404 "
        "before the gate"
    ),
    ("POST", "/api/v1/employees/{pk}/job/{record_id}/correct"): (
        "the employee is looked up first, then the salary or job row: a missing id answers 404 before the gate"
    ),
    ("POST", "/api/v1/employees/{pk}/login"): (
        "the employee is looked up in the visible scope first: a missing id answers 404 before the gate; a "
        "real employee is needed to see the 403"
    ),
    ("POST", "/api/v1/employees/{pk}/note"): (
        "the employee is looked up in the visible scope first: a missing id answers 404 before the gate; a "
        "real employee is needed to see the 403"
    ),
    ("POST", "/api/v1/employees/{pk}/orders/{order_id}/attachments/{attachment_id}/delete"): (
        "the order (or its attachment) is looked up first: a missing id answers 404 before the gate; a real "
        "order is needed"
    ),
    ("POST", "/api/v1/employees/{pk}/orders/{order_id}/cancel"): (
        "the order (or its attachment) is looked up first: a missing id answers 404 before the gate; a real "
        "order is needed"
    ),
    ("POST", "/api/v1/employees/{pk}/orders/{order_id}/edit"): (
        "the order (or its attachment) is looked up first: a missing id answers 404 before the gate; a real "
        "order is needed"
    ),
    ("POST", "/api/v1/employees/{pk}/orders/{order_id}/sign"): (
        "the order (or its attachment) is looked up first: a missing id answers 404 before the gate; a real "
        "order is needed"
    ),
    ("POST", "/api/v1/employees/{pk}/orders/{order_id}/upload"): (
        "the order (or its attachment) is looked up first: a missing id answers 404 before the gate; a real "
        "order is needed"
    ),
    ("POST", "/api/v1/employees/{pk}/profile-request/approve"): (
        "the employee is looked up in the visible scope first: a missing id answers 404 before the gate; a "
        "real employee is needed to see the 403"
    ),
    ("POST", "/api/v1/employees/{pk}/profile-request/reject"): (
        "the employee is looked up in the visible scope first: a missing id answers 404 before the gate; a "
        "real employee is needed to see the 403"
    ),
    ("POST", "/api/v1/employees/{pk}/salary/set"): (
        "the employee is looked up first, then the salary or job row: a missing id answers 404 before the gate"
    ),
    ("POST", "/api/v1/employees/{pk}/salary/{record_id}/correct"): (
        "the employee is looked up first, then the salary or job row: a missing id answers 404 before the gate"
    ),
    ("POST", "/api/v1/employees/{pk}/save"): (
        "the employee is looked up in the visible scope first: a missing id answers 404 before the gate; a "
        "real employee is needed to see the 403"
    ),
    ("POST", "/api/v1/employees/{pk}/setup/{key}"): (
        "the employee is looked up in the visible scope first: a missing id answers 404 before the gate; a "
        "real employee is needed to see the 403"
    ),
    ("POST", "/api/v1/recruitment/candidates/{pk}/convert"): (
        "the vacancy or candidate is looked up in the visible scope first: a missing id answers 404 before the gate"
    ),
    ("POST", "/api/v1/recruitment/candidates/{pk}/files"): (
        "the vacancy or candidate is looked up in the visible scope first: a missing id answers 404 before the gate"
    ),
    ("POST", "/api/v1/recruitment/candidates/{pk}/move"): (
        "the vacancy or candidate is looked up in the visible scope first: a missing id answers 404 before the gate"
    ),
    ("POST", "/api/v1/recruitment/candidates/{pk}/reject"): (
        "the vacancy or candidate is looked up in the visible scope first: a missing id answers 404 before the gate"
    ),
    ("POST", "/api/v1/recruitment/candidates/{pk}/reopen"): (
        "the vacancy or candidate is looked up in the visible scope first: a missing id answers 404 before the gate"
    ),
    ("POST", "/api/v1/recruitment/vacancies/{pk}"): (
        "the vacancy or candidate is looked up in the visible scope first: a missing id answers 404 before the gate"
    ),
    ("POST", "/api/v1/recruitment/vacancies/{pk}/candidates"): (
        "the vacancy or candidate is looked up in the visible scope first: a missing id answers 404 before the gate"
    ),
    ("POST", "/api/v1/reports/views/{pk}"): (
        "the saved view is looked up first (author or manage_saved_views rule): a missing id answers 404 "
        "before the gate"
    ),
    ("POST", "/api/v1/reports/views/{pk}/delete"): (
        "the saved view is looked up first (author or manage_saved_views rule): a missing id answers 404 "
        "before the gate"
    ),
    ("GET", "/api/v1/leave/requests/options"): (
        "needs an own employee record and the leave approval switch as well (leave_requests._requester "
        "answers 403 without them)"
    ),
    ("POST", "/api/v1/leave/requests"): (
        "needs an own employee record and the leave approval switch as well (leave_requests._requester "
        "answers 403 without them)"
    ),
    ("POST", "/api/v1/leave/requests/check"): (
        "needs an own employee record and the leave approval switch as well (leave_requests._requester "
        "answers 403 without them)"
    ),
}

# Path parameters are filled with ids that do not exist: a probe then reaches the gate, and a route that gets past
# the gate answers 404 (or 400/422), which the pass test counts as passed.
MISSING_ID = "999999"
MISSING_UUID = str(UUID(int=1))
FAKE_TOKEN = "fake-token-for-the-guard"  # noqa: S105 (a fake token, not a secret)
SAMPLES: dict[str, str] = {
    "pk": MISSING_ID,
    "employee_id": MISSING_ID,
    "record_id": MISSING_ID,
    "order_id": MISSING_ID,
    "attachment_id": MISSING_ID,
    "event_id": MISSING_ID,
    "question_id": MISSING_ID,
    "section": "identity",  # a personal tab section (employees/sections.py)
    "type": "transfer",  # an event type (employees/models.py EventType)
    "kind": "family",  # a personal list (employees/views.py FORMS)
    "key": "x",  # an unknown key: the setup key of the new hire is still required (ARG_OVERRIDES in the old test)
    "slug": "marital_status",  # a lookup list (lists/registry.py)
    "token": FAKE_TOKEN,
}
PARAM = re.compile(r"\{(\w+)\}")
# Routes that need a real report key or a UUID, not the numeric sample.
REPORT_KEY = "staff-list"  # a report (reports/staff_list.py)

# Statuses for a signed-in user who lacks the right (403, the gate) and for the anonymous caller (401).
REFUSED = 403
UNAUTHENTICATED = 401

# Permission rules that are not a codename: login and public need no probe, staff needs is_staff.
NO_PROBE = {PUBLIC, LOGIN}


def _table() -> dict[tuple[str, str], str]:
    """The table as this install serves it: the welcome route exists only when the welcome app is installed."""
    table = dict(ROUTE_RIGHTS)
    if "welcome" not in settings.INSTALLED_APPS:
        table.pop(("POST", "/api/v1/welcome/demo-requests"), None)
    return table


@lru_cache(maxsize=1)
def _schema() -> dict[str, Any]:
    """The ninja OpenAPI schema, built once per run."""
    return api.get_openapi_schema()


def _live_operations() -> set[tuple[str, str]]:
    """(METHOD, path) of every operation the ninja API serves, from its own schema (as the closed-by-default test)."""
    found: set[tuple[str, str]] = set()
    for path, item in _schema()["paths"].items():
        for method in item:
            if method in {"get", "post", "put", "patch", "delete"}:
                found.add((method.upper(), path))
    return found


def _concrete(path: str) -> str:
    """The path with every {param} replaced by a sample that does not exist (a real report key, a UUID for the
    staff import, the fake token for the order print job)."""

    def fill(match: re.Match[str]) -> str:
        name = match.group(1)
        if path.startswith("/api/v1/reports/") and name == "key":
            return REPORT_KEY
        if path.startswith("/api/v1/staff-import/") and name == "pk":
            return MISSING_UUID
        return SAMPLES.get(name, MISSING_ID)

    return PARAM.sub(fill, path)


def _codenames(rule: str) -> tuple[str, ...]:
    """The codenames a probe user must hold to pass the rule: all of "a+b", the first of "a|b"."""
    if "|" in rule:
        return (rule.split("|", 1)[0],)
    return tuple(rule.split("+"))


def _grant(user: User, codenames: tuple[str, ...]) -> None:
    for full in codenames:
        app_label, codename = full.split(".", 1)
        user.user_permissions.add(Permission.objects.get(content_type__app_label=app_label, codename=codename))


_USERS = iter(range(10**9))


def _client_for(codenames: tuple[str, ...], *, staff: bool = False) -> Client:
    """A signed-in client holding exactly these codenames (and is_staff when asked). The first request runs the
    daily MACS sync (employees/daily_sync.py), a write that is not the route's, so it is done here, before probing.
    The probe's own request is then the only write that can happen, and it runs in a rolled-back savepoint."""
    user = User.objects.create_user(f"guard_api_{next(_USERS)}", password="x-long-pass-123")  # noqa: S106
    user.groups.clear()  # new users get the Employee group automatically (accounts/signals.py)
    user.is_staff = staff
    user.save(update_fields=["is_staff"])
    _grant(user, codenames)
    client = Client()
    client.force_login(user)
    client.get("/api/v1/meta")
    return client


def _db_state() -> str:
    """A digest of every row of the guarded apps: any insert, update or delete changes it."""
    digest = hashlib.sha256()
    for model in apps.get_models():
        if model._meta.app_label not in {"auth", "accounts", "macs", "employees", "leave", "lists", "reports", "logs"}:
            continue
        fields = [f.attname for f in model._meta.concrete_fields]
        for row in model._base_manager.order_by("pk").values_list(*fields):
            digest.update(repr((model._meta.label, row)).encode())
    return digest.hexdigest()


def _sample(schema: dict[str, Any], root: dict[str, Any], depth: int = 0) -> Any:
    """A value the OpenAPI schema accepts: every required field, the first enum value, a one-letter string, 1, false,
    an empty list. Optional fields are left out, so the defaults apply. A ninja body is validated BEFORE the handler
    runs, so a probe without a valid body would be answered 400 before the gate: this builds one generically."""
    if depth > 12:
        return None
    if "$ref" in schema:
        return _sample(root["components"]["schemas"][schema["$ref"].rsplit("/", 1)[-1]], root, depth + 1)
    if "allOf" in schema:
        merged: dict[str, Any] = {}
        for part in schema["allOf"]:
            value = _sample(part, root, depth + 1)
            if isinstance(value, dict):
                merged.update(value)
        return merged
    for choice in ("anyOf", "oneOf"):
        if choice in schema:
            options = [o for o in schema[choice] if o.get("type") != "null"]
            return _sample(options[0], root, depth + 1) if options else None
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "object" or (kind is None and "properties" in schema):
        props = schema.get("properties", {})
        return {name: _sample(props[name], root, depth + 1) for name in schema.get("required", []) if name in props}
    if kind == "array":
        return []
    if kind in {"integer", "number"}:
        return max(1, int(schema.get("minimum", 1)))
    if kind == "boolean":
        return False
    if kind == "string":
        if schema.get("format") == "date":
            return "2026-01-01"
        if schema.get("format") == "date-time":
            return "2026-01-01T00:00:00+00:00"
        return "x" * max(1, int(schema.get("minLength", 1)))
    return None


def _body(key: tuple[str, str]) -> tuple[str, bytes]:
    """The content type and payload a route accepts, built from its OpenAPI requestBody. A JSON body gets a sample
    that satisfies its schema. A multipart form (the employee forms carry a photo) gets every required field as "{}",
    which is valid JSON for the JSON-carrying fields. No body is sent for GET and for routes with no request body."""
    method, path = key
    if method == "GET":
        return "application/json", b""
    root = _schema()
    request_body = root["paths"][path][method.lower()].get("requestBody")
    if not request_body:
        return "application/json", b""
    content = request_body.get("content", {})
    if "application/json" in content:
        sample = _sample(content["application/json"]["schema"], root)
        return "application/json", json.dumps(sample).encode()
    if "multipart/form-data" in content:
        required = content["multipart/form-data"]["schema"].get("required", [])
        return MULTIPART_CONTENT, encode_multipart(BOUNDARY, {name: "{}" for name in required})
    return "application/json", b""


def _reply(
    client: Client, method: str, url: str, body: tuple[str, bytes] = ("application/json", b"")
) -> tuple[int, str]:
    """One request in a savepoint that is rolled back, so a write that gets past the gate does not change the next
    probe. Returns the status code and the start of the answer (for the failure message)."""
    content_type, payload = body
    with transaction.atomic():
        response = client.generic(method, url, data=payload, content_type=content_type)
        transaction.set_rollback(True)
    return int(response.status_code), response.content[:160].decode("utf-8", "replace")


def _send(client: Client, method: str, url: str) -> int:
    return _reply(client, method, url)[0]


def _label(key: tuple[str, str]) -> str:
    return f"{key[0]} {key[1]}"


def _probes() -> list[tuple[str, str]]:
    return sorted(_table())


def _needs_probe(key: tuple[str, str]) -> bool:
    return _table()[key] not in NO_PROBE and key not in NOT_PROVEN


def test_every_api_route_is_in_the_table() -> None:
    """Set equality between the live operations and ROUTE_RIGHTS: a new route forces a ruling, a stale one fails."""
    live = _live_operations()
    table = set(_table())
    new = sorted(live - table)
    stale = sorted(table - live)
    assert not new and not stale, f"routes without a ruling: {new}; table entries with no route: {stale}"


def test_public_routes_match_the_closed_by_default_allow_list() -> None:
    """The public routes are exactly the operations the closed-by-default test lets an anonymous caller reach
    (its ALLOWED set and its PUBLIC_BY_DESIGN token routes, app/api/tests/test_closed_by_default.py)."""
    from api.tests.test_closed_by_default import ALLOWED, PUBLIC_BY_DESIGN

    allowed = {(method.upper(), path) for path, method in (*ALLOWED, *PUBLIC_BY_DESIGN)}
    public = {key for key, rule in _table().items() if rule == PUBLIC}
    assert public == allowed, (
        f"public here but not there: {sorted(public - allowed)}; there but not here: {sorted(allowed - public)}"
    )


def test_table_values_are_known() -> None:
    """Every value is public, login, staff, or a codename expression (a+b, a|b) with app.codename parts."""
    codename = r"[a-z_]+\.[a-z_]+"
    pattern = re.compile(rf"^(public|login|staff|{codename}([+|]{codename})*)$")
    bad = {key: value for key, value in _table().items() if not pattern.match(value)}
    assert not bad, f"unknown right values: {bad}"


def test_not_proven_entries_are_real_and_reasoned() -> None:
    """Every NOT_PROVEN key is a table route that needs a probe, and each has a reason."""
    table = _table()
    problems = []
    for key, reason in NOT_PROVEN.items():
        if key not in table:
            problems.append(f"{key} is not in the table")
        elif table[key] in NO_PROBE:
            problems.append(f"{key} needs no probe ({table[key]}); remove it from NOT_PROVEN")
        if not reason.strip():
            problems.append(f"{key} has no reason")
    assert not problems, "; ".join(problems)


@pytest.mark.django_db
@pytest.mark.parametrize("key", [pytest.param(k, id=_label(k)) for k in _probes() if _table()[k] != PUBLIC])
def test_anonymous_is_refused(key: tuple[str, str]) -> None:
    """A caller without a session gets 401 on every non-public route, login-only ones included (api/main.py:
    django_auth, closed by default). Public routes are covered by test_public_routes_are_not_refused."""
    method, path = key
    status = _send(Client(), method, _concrete(path))
    assert status == UNAUTHENTICATED, f"{method} {path} answered {status} to an anonymous caller"


@pytest.mark.django_db
@pytest.mark.parametrize("key", [pytest.param(k, id=_label(k)) for k in _probes() if _table()[k] == PUBLIC])
def test_public_routes_are_not_refused(key: tuple[str, str]) -> None:
    """A public route stays open to an anonymous caller: never 401 (token routes answer 404 to an unknown token)."""
    method, path = key
    status = _send(Client(), method, _concrete(path))
    assert status != UNAUTHENTICATED, f"{method} {path} must stay open to anonymous callers, answered {status}"


@pytest.mark.django_db
@pytest.mark.parametrize("key", [pytest.param(k, id=_label(k)) for k in _probes() if _needs_probe(k)])
def test_user_without_permission_is_refused(key: tuple[str, str]) -> None:
    """A signed-in user without the right gets 403. The probe user holds view_employees (so the visible-employee
    scope is not the thing refusing) unless the rule itself names it. A staff rule is probed with is_staff off.
    A write changes no row."""
    method, path = key
    rule = _table()[key]
    if rule == STAFF:
        client = _client_for((), staff=False)
    else:
        held = tuple(c for c in (VIEW_EMP,) if c not in _codenames(rule))
        client = _client_for(held)
    before = _db_state() if method != "GET" else ""
    status, answer = _reply(client, method, _concrete(path), _body(key))
    assert status == REFUSED, f"{method} {path} ({rule}) answered {status} to a user without it, expected 403: {answer}"
    if method != "GET":
        assert _db_state() == before, f"{method} {path} changed the database for a user without the right"


@pytest.mark.django_db
@pytest.mark.parametrize("key", [pytest.param(k, id=_label(k)) for k in _probes() if _needs_probe(k)])
def test_user_with_permission_passes_the_gate(key: tuple[str, str]) -> None:
    """A user with the rule's codenames (or is_staff), plus view_employees so the employee is visible, gets past the
    gate: not 401, not 403, and no 5xx. A missing object (404) or a bad body (400/422) is a pass."""
    method, path = key
    rule = _table()[key]
    if rule == STAFF:
        client = _client_for((VIEW_EMP,), staff=True)
    else:
        client = _client_for(tuple(dict.fromkeys((*_codenames(rule), VIEW_EMP))))
    status, answer = _reply(client, method, _concrete(path), _body(key))
    assert status not in {UNAUTHENTICATED, REFUSED} and status < 500, (
        f"{method} {path} ({rule}) answered {status} to a user who holds it: {answer}"
    )


@pytest.mark.django_db
@pytest.mark.parametrize("key", sorted(REPORTS))
def test_report_needs_are_enforced(key: str) -> None:
    """Port of the old report-needs test to the report API routes: a report's own `needs` (registry.can_open) decide.
    Without them the page, print and Excel are refused with 403; with them they open (200). The base user holds
    view_reports, view_employees and export_lists."""
    report = REPORTS[key]
    base = ("reports.view_reports", VIEW_EMP, "accounts.export_lists")
    without = _client_for(base)
    with_needs = _client_for((*base, *report.needs))
    missing = [p for p in report.needs if p not in base]
    expect = REFUSED if missing else 200
    urls = {
        "page": f"/api/v1/reports/{key}",
        "print": f"/api/v1/reports/{key}/print",
        "excel": f"/api/v1/reports/{key}/excel",
    }
    problems: list[str] = []
    for label, url in urls.items():
        got = _send(without, "GET", url)
        if got != expect:
            problems.append(f"{label} without {missing or 'the needs'}: {got}, expected {expect}")
        got = _send(with_needs, "GET", url)
        if got != 200:
            problems.append(f"{label} with the needs: {got}, expected 200")
    assert not problems, f"report {key}: " + "; ".join(problems)
