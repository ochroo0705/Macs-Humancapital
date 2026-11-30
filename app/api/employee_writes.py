"""The employee page's form state and save, as the React page calls them:

- GET /api/v1/employees/{pk}/page-form: the fields of the header, work and bank forms (the salary fields carry the
  `si-` prefix), their stored values, and the `loaded` snapshots the stale check needs.
- POST /api/v1/employees/{pk}/save (multipart): the values the page holds, a photo and the chosen tab.
- POST /api/v1/employees/{pk}/personal/sections/{section} (JSON): one personal-tab section's values, its clash
  choices and its `loaded` snapshot.
- GET /api/v1/employees/{pk}/personal/{kind}/form: one personal-list row's pop-up (add, or edit with `key`): its
  fields, its hidden `loaded_*` values and the address's city/district/street presets.
- POST /api/v1/employees/{pk}/personal/{kind} (add), POST .../{kind}/{key} (edit) and POST .../{kind}/{key}/delete
  (JSON `values` with the form's fields and hidden `loaded_*` values).

The rules are employees.services.page_writes (save_page, page_form_state, row_form, add_row, edit_row, delete_row)
and the stale check is employees.stale.
This module reads the JSON the page sends, builds the POST the Django page would have sent (so save_page runs
unchanged) and presents the result. A clash or an invalid field is a business outcome: it answers 200 with the
result. A missing right is 403 (code "forbidden"), a row outside the user's scope is 404, no login is 401.
"""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast

from accounts.models import User
from django import forms as django_forms
from django.core.exceptions import PermissionDenied
from django.db.models import Model
from django.forms import BaseForm
from django.forms import Form as DjangoForm
from django.http import Http404, HttpRequest, HttpResponse, QueryDict
from django.utils import timezone
from django.utils.datastructures import MultiValueDict
from employees import access, sections, self_edit, stale
from employees.forms import CreateLoginForm, EmployeeForm
from employees.models import Employee
from employees.services import page_writes, profile_requests
from employees.services import personal_writes as pw
from employees.services.detail_page import needs_setup
from employees.services.form_schema import describe_form, empty_lists, hidden_values
from employees.services.profile_requests import ProfileRequestError
from ninja import File, Form, Router, Schema
from ninja.errors import HttpError
from ninja.files import UploadedFile
from ninja.security import django_auth

from api.errors import ApiError, form_error_payload
from api.popups import FORBIDDEN as _FORBIDDEN
from api.popups import NOT_FOUND as _NOT_FOUND
from api.popups import EmployeeFormChoiceOut as EmployeeFormChoiceOut  # re-exported for api.hire
from api.popups import EmployeeFormFieldOut, money_kinds, service_errors

employee_write_router = Router(tags=["employees"])

_BAD_VALUES = "Хадгалах мэдээлэл буруу байна."
_PHOTO_FIELDS = ("photo", "photo_clear")  # the photo has its own part in the save, not a box in the form
_STALE_FORM = "Хуудсыг дахин ачаалж, дахин оролдоно уу."  # a save without the snapshot the page showed


class EmployeeFormPageOut(Schema):
    loaded: str  # the header/work/bank form's snapshot (JSON), posted back as `loaded`; "" without that form
    si_loaded: str  # the salary form's snapshot (JSON), posted back as `si-loaded`; "" without that form
    fields: list[EmployeeFormFieldOut]


class EmployeeWriteResultOut(Schema):
    ok: bool
    field_errors: dict[str, list[str]]  # by HTML name (salary fields carry «si-»)
    form_errors: list[str]
    conflicts: dict[str, str]  # HTML name -> the value MACS stored meanwhile, as the user reads it
    loaded: str  # a fresh snapshot of the header/work/bank form on the stored employee
    si_loaded: str  # a fresh snapshot of the salary form on the stored employee, "" without the salary right
    tab: str  # on success the posted tab; on failure the tab that shows the first error
    pending: list[str] = []  # an owner's save: the approval fields sent to HR as a profile request (not yet written)


class EmployeeWriteSectionIn(Schema):
    values: dict[str, str]  # the section's fields by HTML name, as the page would post them
    resolve: dict[str, str] = {}  # a clash's choice by field name: "mine" or "theirs"
    # the personal tab's `loaded` snapshot (stale check); HR must send it (missing or empty: 400), an owner may omit it
    loaded: str | None = None


class EmployeeFormEmptyListOut(Schema):
    slug: str
    label: str


class EmployeeFormOut(Schema):
    title: str  # the pop-up's title, «<list>: нэмэх» for an add, «<list>: засах» for an edit
    fields: list[EmployeeFormFieldOut]
    hidden: dict[str, str]  # the hidden loaded_* values (the stale check); post them back with the row
    empty_lists: list[EmployeeFormEmptyListOut]  # code lists the form needs that have no entries yet
    can_delete: bool  # true on an edit


class EmployeeWriteRowIn(Schema):
    values: dict[str, str]  # the row form's fields and hidden loaded_* values, by HTML name


class EmployeeWriteNoteIn(Schema):
    text: str  # a blank text (after the strip) writes nothing and still answers 204


class ProfileRequestNoteIn(Schema):
    note: str  # HR's reason for a rejection; a blank note answers ok false


class EmployeeWriteLoginIn(Schema):
    username: str


class EmployeeWriteLoginOut(Schema):
    username: str
    password: str  # the temporary password, shown once; the response is no-store


def _user(request: HttpRequest) -> User:
    assert isinstance(request.user, User)
    return request.user


def _scoped_employee(user: User, pk: int) -> Employee:
    employee = access.visible_employees(user).filter(pk=pk).first()
    if employee is None:
        raise HttpError(404, _NOT_FOUND)
    return employee


def _require_a_right(user: User) -> None:
    if not (access.can_manage(user) or access.can_manage_salary(user)):
        raise ApiError(403, [_FORBIDDEN], code="forbidden")


def _hr_personal(user: User, employee: Employee) -> bool:
    """The HR rights a personal read or write needs: the manage right and the personal right on this employee."""
    return access.can_manage(user) and access.can_view_personal(user, employee)


def _require_personal(request: HttpRequest, pk: int, kind: str) -> Employee:
    """A personal-row route's scope: the employee the user may see (404), then the HR rights (manage and personal) or
    the owner's right to change this kind of own record (403 otherwise)."""
    user = _user(request)
    employee = _scoped_employee(user, pk)
    hr = access.can_manage(user) and access.can_view_personal(user, employee)
    if not (hr or access.can_edit_own_kind(user, employee, kind)):
        raise ApiError(403, [_FORBIDDEN], code="forbidden")
    return employee


def _correction_form_out(form: BaseForm, which: str) -> dict[str, Any]:
    """The pop-up of a correction. The amount is a MoneyField: its box takes the money kind, not a plain text box."""
    # A ModelForm (the job correction) is a BaseForm, not a Form; the describe helpers only read the form's fields.
    shown = cast(DjangoForm, form)
    fields = describe_form(shown)
    money_kinds(form, fields)
    return {
        "title": page_writes.CORRECTION_TITLES[which],
        "fields": fields,
        "hidden": hidden_values(shown),
        "empty_lists": empty_lists(shown),
        "can_delete": False,
    }


def _correction_get(request: HttpRequest, pk: int, which: str, record_id: int | None) -> dict[str, Any]:
    user = _user(request)
    employee = _scoped_employee(user, pk)
    with service_errors():
        form = page_writes.correction_form(user, employee, which, record_id)
    return _correction_form_out(form, which)


def _correction_post(
    request: HttpRequest, pk: int, which: str, record_id: int | None, payload: EmployeeWriteRowIn
) -> dict[str, Any]:
    user = _user(request)
    employee = _scoped_employee(user, pk)
    with service_errors():
        result = page_writes.submit_correction(user, employee, which, record_id, payload.values)
    return _row_out(result)


@contextmanager
def _row_errors() -> Iterator[None]:
    """An unknown personal list or row is a 404 in the API's own shape (the rules raise Http404); a row save without
    the loaded values its form showed is a 400 (nothing written)."""
    try:
        yield
    except Http404:
        raise HttpError(404, _NOT_FOUND) from None
    except page_writes.RowSnapshotMissing:
        raise ApiError(400, [_STALE_FORM]) from None


def _row_out(result: page_writes.RowResult) -> dict[str, Any]:
    return {
        "ok": result.ok,
        "field_errors": result.field_errors,
        "form_errors": result.form_errors,
        "conflicts": {},
        "loaded": "",
        "si_loaded": "",
        "tab": "",
    }


def _require_snapshots(user: User, post: QueryDict) -> None:
    """A save must carry the snapshot of each form the user may change (the stale check needs it): `loaded` for the
    header/work/bank form, `si-loaded` for the salary form. The page always sends them; without them, 400."""
    if access.can_manage(user) and not post.get(stale.LOADED):
        raise ApiError(400, [_STALE_FORM])
    if access.can_manage_salary(user) and not post.get(f"si-{stale.LOADED}"):
        raise ApiError(400, [_STALE_FORM])


def _post_from(values_json: str, tab: str, photo_clear: bool, photo: UploadedFile | None) -> QueryDict:
    """The POST the Django page would send: every value by its HTML name, the tab, the photo's checkbox and the
    photo's name (so a photo the browser refuses lands in field_errors, as its box would)."""
    try:
        values = json.loads(values_json)
    except ValueError:
        raise ApiError(400, [_BAD_VALUES]) from None
    if not isinstance(values, dict) or not all(
        isinstance(name, str) and isinstance(value, str) for name, value in values.items()
    ):
        raise ApiError(400, [_BAD_VALUES])
    post: QueryDict = QueryDict(mutable=True)
    for name, value in values.items():
        post[name] = value
    post["tab"] = tab
    if photo_clear:
        post["photo_clear"] = "on"
    if photo is not None:
        post["photo"] = photo.name or "photo"
    return post


@employee_write_router.get("/{pk}/page-form", auth=django_auth, response=EmployeeFormPageOut)
def employee_page_form(request: HttpRequest, pk: int) -> dict[str, Any]:
    """The header, work and bank fields and the salary fields of one employee the user may see, with their stored
    values (404 outside the user's scope; 403 without the manage or the salary right)."""
    user = _user(request)
    employee = _scoped_employee(user, pk)
    _require_a_right(user)
    form, si_form = page_writes.page_form_state(user, employee)
    fields: list[dict[str, object]] = []
    if form is not None:
        names = [name for name in form.fields if name not in _PHOTO_FIELDS]
        fields.extend(describe_form(form, names=names))
    if si_form is not None:
        fields.extend(describe_form(si_form))  # the salary form's HTML names carry its «si-» prefix
    return {
        "loaded": stale.snapshot(form) if form is not None else "",
        "si_loaded": stale.snapshot(si_form) if si_form is not None else "",
        "fields": fields,
    }


@employee_write_router.post("/{pk}/save", auth=django_auth, response=EmployeeWriteResultOut)
def employee_save(
    request: HttpRequest,
    pk: int,
    values_json: Form[str],
    photo: File[UploadedFile | None] = None,
    photo_clear: Form[bool] = False,
    tab: Form[str] = "",
) -> dict[str, Any]:
    """Save what the user may change on the employee page. `values_json` is a JSON object of HTML name -> string
    (the fields, `loaded`, `si-loaded` and any `resolve-<name>`). Business outcomes answer 200 with the result."""
    user = _user(request)
    employee = _scoped_employee(user, pk)
    _require_a_right(user)
    post = _post_from(values_json, tab, photo_clear, photo)
    _require_snapshots(user, post)
    files = MultiValueDict({"photo": [photo]}) if photo is not None else MultiValueDict()
    # The React page posts only the fields it changed: the salary fields it did not post are completed from si-loaded.
    result = page_writes.save_page(user, employee, post, files, complete_salary=True)
    stored = Employee.objects.get(pk=employee.pk)
    si_loaded = stale.snapshot(page_writes.salary_form(stored)) if access.can_manage_salary(user) else ""
    return {
        "ok": result.ok,
        "field_errors": result.field_errors,
        "form_errors": result.form_errors,
        "conflicts": result.conflicts,
        "loaded": result.loaded,
        "si_loaded": si_loaded,
        "tab": result.tab,
    }


@employee_write_router.post("/{pk}/personal/sections/{section}", auth=django_auth, response=EmployeeWriteResultOut)
def employee_personal_section_save(
    request: HttpRequest, pk: int, section: str, payload: EmployeeWriteSectionIn
) -> dict[str, Any]:
    """Save one section of the personal tab (the same save as the Django section form). HR (manage and personal
    rights) saves as before. The owner saves their own section: direct fields at once, approval fields as a profile
    request (`pending` lists them). Business outcomes answer 200 with the result; an unknown section is 404, anyone
    else is 403."""
    user = _user(request)
    employee = _scoped_employee(user, pk)
    if section not in sections.SECTIONS:
        raise HttpError(404, _NOT_FOUND)
    post: QueryDict = QueryDict(mutable=True)
    for name, value in payload.values.items():
        post[name] = value
    for name, choice in payload.resolve.items():
        post[f"{stale.RESOLVE}{name}"] = choice
    if access.can_manage(user) and access.can_view_personal(user, employee):
        if payload.loaded is None:  # the key is absent: the same 400 the required field gave before
            raise ApiError(400, [], field_errors={stale.LOADED: ["Field required"]})
        if not payload.loaded:
            raise ApiError(400, [_STALE_FORM])
        post[stale.LOADED] = payload.loaded
        result = page_writes.save_section(user, employee, section, post)
    elif access.can_edit_own(user, employee):
        # A direct field is written at once, so its save needs the snapshot it was shown (the HR branch's rule).
        # Approval fields only become requests and may come without it.
        approval = self_edit.approval_fields()
        direct = [
            name
            for name in sections.SECTIONS[section]
            if name in payload.values and self_edit.field_tier(name, approval) == "direct"
        ]
        if direct and payload.loaded is None:
            raise ApiError(400, [], field_errors={stale.LOADED: ["Field required"]})
        if direct and not payload.loaded:
            raise ApiError(400, [_STALE_FORM])
        if payload.loaded:
            post[stale.LOADED] = payload.loaded
        try:
            result = page_writes.save_own_section(user, employee, section, post)
        except PermissionDenied:
            raise ApiError(403, [_FORBIDDEN], code="forbidden") from None
    else:
        raise ApiError(403, [_FORBIDDEN], code="forbidden")
    return {
        "ok": result.ok,
        "field_errors": result.field_errors,
        "form_errors": result.form_errors,
        "conflicts": result.conflicts,
        "loaded": result.loaded,
        "si_loaded": "",  # a section save does not touch the salary form
        "tab": result.tab,
        "pending": list(result.pending),
    }


class ProfileRequestItemOut(Schema):
    name: str  # the form's field name
    label: str  # the field's label on the employee form
    old: str  # the stored value, as the user reads it
    new: str  # the requested value, as the user reads it


class ProfileRequestOut(Schema):
    open: bool
    id: int | None
    requester: str
    created: str
    items: list[ProfileRequestItemOut]


class ProfileRequestResultOut(Schema):
    ok: bool
    message: str  # the text the page shows; a refused action answers ok false with its text


def _shown(field: django_forms.Field, raw: Any) -> str:
    """A stored or requested value as the user reads it: a choice or a foreign key shows its label, never its code."""
    if raw is None or raw is False or raw == "":
        return ""
    if isinstance(raw, Model):
        return str(raw)
    if isinstance(field, django_forms.ModelChoiceField):
        found = field.queryset.filter(pk=raw).first()
        return str(found) if found is not None else str(raw)
    if isinstance(field, django_forms.ChoiceField):
        for value, label in field.choices:
            if str(value) == str(raw):
                return str(label)
    return str(raw)


def _profile_request_out(user: User, employee: Employee) -> dict[str, Any]:
    """The employee's pending request with each field's label, stored value and requested value."""
    pending = profile_requests.open_for(employee)
    if pending is None:
        return {"open": False, "id": None, "requester": "", "created": "", "items": []}
    stored = Employee.objects.get(pk=employee.pk)
    form = EmployeeForm(employee=stored, user=user)
    names = [name for names in sections.SECTIONS.values() for name in names if name in pending.values]
    items = []
    for name in names:
        field = form.fields[name]
        old = form.get_initial_for_field(field, name)
        items.append(
            {
                "name": name,
                "label": str(field.label or name),
                "old": _shown(field, old),
                "new": _shown(field, pending.values[name]),
            }
        )
    requester = pending.requester
    return {
        "open": True,
        "id": pending.pk,
        "requester": requester.get_full_name() or requester.get_username(),
        "created": timezone.localtime(pending.created_at).strftime("%Y-%m-%d %H:%M"),
        "items": items,
    }


def _profile_request_decide(employee: Employee, action: Any, done: str = "") -> dict[str, Any]:
    """Run one decision on the open request; a refused one answers ok false with its text."""
    pending = profile_requests.open_for(employee)
    if pending is None:
        return {"ok": False, "message": profile_requests.NOT_FOUND}
    try:
        action(pending)
    except ProfileRequestError as error:
        return {"ok": False, "message": str(error)}
    return {"ok": True, "message": done}


@employee_write_router.get("/{pk}/profile-request", auth=django_auth, response=ProfileRequestOut)
def employee_profile_request(request: HttpRequest, pk: int) -> dict[str, Any]:
    """The employee's open profile change request (the old and new values). HR with the manage right or the owner
    may read it; the owner sees only their own employee. Anyone else: 403; outside the scope: 404."""
    user = _user(request)
    employee = _scoped_employee(user, pk)
    if not (_hr_personal(user, employee) or access.can_edit_own(user, employee)):
        raise ApiError(403, [_FORBIDDEN], code="forbidden")
    return _profile_request_out(user, employee)


@employee_write_router.post("/{pk}/profile-request/approve", auth=django_auth, response=ProfileRequestResultOut)
def employee_profile_request_approve(request: HttpRequest, pk: int) -> dict[str, Any]:
    """HR applies the open request through the HR write path; a refused approval answers ok false."""
    user = _user(request)
    employee = _scoped_employee(user, pk)
    if not _hr_personal(user, employee):
        raise ApiError(403, [_FORBIDDEN], code="forbidden")
    return _profile_request_decide(
        employee, lambda pending: profile_requests.approve(pending, user), profile_requests.APPROVED
    )


@employee_write_router.post("/{pk}/profile-request/reject", auth=django_auth, response=ProfileRequestResultOut)
def employee_profile_request_reject(request: HttpRequest, pk: int, payload: ProfileRequestNoteIn) -> dict[str, Any]:
    """HR closes the open request without applying it; the note (required) says why. A blank note answers ok false."""
    user = _user(request)
    employee = _scoped_employee(user, pk)
    if not _hr_personal(user, employee):
        raise ApiError(403, [_FORBIDDEN], code="forbidden")
    return _profile_request_decide(
        employee, lambda pending: profile_requests.reject(pending, user, payload.note), profile_requests.REJECTED
    )


@employee_write_router.post("/{pk}/profile-request/withdraw", auth=django_auth, response=ProfileRequestResultOut)
def employee_profile_request_withdraw(request: HttpRequest, pk: int) -> dict[str, Any]:
    """The owner takes back their own open request. Anyone else: 403."""
    user = _user(request)
    employee = _scoped_employee(user, pk)
    if not access.can_edit_own(user, employee):
        raise ApiError(403, [_FORBIDDEN], code="forbidden")
    return _profile_request_decide(employee, lambda pending: profile_requests.withdraw(pending, user))


# The GET form route is registered before the POST {kind}/{key} routes: Django matches the first path that fits, so
# .../personal/address/form must not fall through to the edit route with key "form". The section route above stays
# first for POST .../personal/sections/{section}.
@employee_write_router.get("/{pk}/personal/{kind}/form", auth=django_auth, response=EmployeeFormOut)
def employee_personal_row_form(
    request: HttpRequest,
    pk: int,
    kind: str,
    key: int | None = None,
    city: str | None = None,
    district: str | None = None,
    street: str | None = None,
) -> dict[str, Any]:
    """The pop-up of one personal-list row: an add form (no key) or the edit form of the row `key`. An address takes
    city, district and street as presets so the district choices follow the city (the Django pop-up's rule)."""
    employee = _require_personal(request, pk, kind)
    overrides = {
        name: value for name, value in (("city", city), ("district", district), ("street", street)) if value is not None
    }
    with _row_errors():
        form = page_writes.row_form(kind, employee, key, overrides)
    title = f"{pw.TITLES[kind]}: {'засах' if key is not None else 'нэмэх'}"
    return {
        "title": title,
        "fields": describe_form(form),
        "hidden": hidden_values(form),
        "empty_lists": empty_lists(form),
        "can_delete": key is not None,
    }


@employee_write_router.post("/{pk}/personal/{kind}", auth=django_auth, response=EmployeeWriteResultOut)
def employee_personal_row_add(request: HttpRequest, pk: int, kind: str, payload: EmployeeWriteRowIn) -> dict[str, Any]:
    """Add one row of a personal list. A refused form answers 200 with ok false; an unknown list is 404."""
    user = _user(request)
    employee = _require_personal(request, pk, kind)
    with _row_errors():
        result = page_writes.add_row(user, employee, kind, payload.values)
    return _row_out(result)


@employee_write_router.post("/{pk}/personal/{kind}/{key}", auth=django_auth, response=EmployeeWriteResultOut)
def employee_personal_row_edit(
    request: HttpRequest, pk: int, kind: str, key: int, payload: EmployeeWriteRowIn
) -> dict[str, Any]:
    """Change one row of a personal list if it still matches the loaded values posted back (a changed row answers
    200 with ok false and the message in form_errors). Missing loaded values: 400, nothing written; unknown row: 404."""
    user = _user(request)
    employee = _require_personal(request, pk, kind)
    with _row_errors():
        result = page_writes.edit_row(user, employee, kind, key, payload.values)
    return _row_out(result)


@employee_write_router.post("/{pk}/personal/{kind}/{key}/delete", auth=django_auth, response=EmployeeWriteResultOut)
def employee_personal_row_delete(
    request: HttpRequest, pk: int, kind: str, key: int, payload: EmployeeWriteRowIn
) -> dict[str, Any]:
    """Delete one row of a personal list, on the loaded values posted back (same rules as the edit)."""
    user = _user(request)
    employee = _require_personal(request, pk, kind)
    with _row_errors():
        result = page_writes.delete_row(user, employee, kind, key, payload.values)
    return _row_out(result)


# The salary and job corrections: the specific paths (set, correct) never shadow one another; each GET .../form is the
# pop-up of the POST on the same path without .../form.
@employee_write_router.get("/{pk}/salary/set/form", auth=django_auth, response=EmployeeFormOut)
def employee_salary_set_form(request: HttpRequest, pk: int) -> dict[str, Any]:
    """The pop-up to set the first salary (404 outside the user's scope; 403 without the salary right or once a salary
    exists)."""
    return _correction_get(request, pk, "set-salary", None)


@employee_write_router.post("/{pk}/salary/set", auth=django_auth, response=EmployeeWriteResultOut)
def employee_salary_set(request: HttpRequest, pk: int, payload: EmployeeWriteRowIn) -> dict[str, Any]:
    """Set the first salary and write its activity entry. A refused form answers 200 with ok false."""
    return _correction_post(request, pk, "set-salary", None, payload)


@employee_write_router.get("/{pk}/salary/{record_id}/correct/form", auth=django_auth, response=EmployeeFormOut)
def employee_salary_correct_form(request: HttpRequest, pk: int, record_id: int) -> dict[str, Any]:
    """The pop-up to correct one salary row (403 for a scheduled row; 404 for another employee's row)."""
    return _correction_get(request, pk, "correct-salary", record_id)


@employee_write_router.post("/{pk}/salary/{record_id}/correct", auth=django_auth, response=EmployeeWriteResultOut)
def employee_salary_correct(
    request: HttpRequest, pk: int, record_id: int, payload: EmployeeWriteRowIn
) -> dict[str, Any]:
    """Correct one salary row; the reason is required. A refused correction answers 200 with ok false."""
    return _correction_post(request, pk, "correct-salary", record_id, payload)


@employee_write_router.get("/{pk}/job/{record_id}/correct/form", auth=django_auth, response=EmployeeFormOut)
def employee_job_correct_form(request: HttpRequest, pk: int, record_id: int) -> dict[str, Any]:
    """The pop-up to correct one job row (403 without the manage right or for a scheduled row)."""
    return _correction_get(request, pk, "correct-job", record_id)


@employee_write_router.post("/{pk}/job/{record_id}/correct", auth=django_auth, response=EmployeeWriteResultOut)
def employee_job_correct(request: HttpRequest, pk: int, record_id: int, payload: EmployeeWriteRowIn) -> dict[str, Any]:
    """Correct one job row; the reason is required. A refused correction answers 200 with ok false."""
    return _correction_post(request, pk, "correct-job", record_id, payload)


@employee_write_router.post("/{pk}/note", auth=django_auth, response={204: None})
def employee_note_add(request: HttpRequest, pk: int, payload: EmployeeWriteNoteIn) -> tuple[int, None]:
    """Add a note to the employee's activity log (a manager's right; 404 outside the user's scope, 403 without it)."""
    user = _user(request)
    employee = _scoped_employee(user, pk)
    if not access.can_manage(user):
        raise ApiError(403, [_FORBIDDEN], code="forbidden")
    page_writes.add_note(user, employee, payload.text)
    return 204, None


@employee_write_router.post("/{pk}/setup/{key}", auth=django_auth, response={204: None})
def employee_setup_toggle(request: HttpRequest, pk: int, key: str) -> tuple[int, None]:
    """Tick or untick one setup item (Бүрдүүлэлт) while the employee's checklist is open. 403 without the manage right
    or once the checklist is closed; a system item answers 400."""
    user = _user(request)
    employee = _scoped_employee(user, pk)
    if not (access.can_manage(user) and needs_setup(employee)):
        raise ApiError(403, [_FORBIDDEN], code="forbidden")
    try:
        page_writes.toggle_setup(user, employee, key)
    except ValueError:
        raise ApiError(400, [_BAD_VALUES]) from None
    return 204, None


@employee_write_router.post("/{pk}/login", auth=django_auth, response=EmployeeWriteLoginOut)
def employee_login_create(
    request: HttpRequest, response: HttpResponse, pk: int, payload: EmployeeWriteLoginIn
) -> dict[str, Any]:
    """Create the employee's login and answer its temporary password once (no-store). An invalid username is a 400
    with field_errors["username"]; a refused creation (a second login, a taken name) is a 400 with form_errors."""
    user = _user(request)
    employee = _scoped_employee(user, pk)
    if not access.can_manage(user):
        raise ApiError(403, [_FORBIDDEN], code="forbidden")
    form = CreateLoginForm({"username": payload.username})
    if not form.is_valid():
        raise ApiError(400, **form_error_payload(form))
    try:
        login_name, password = page_writes.create_login(user, employee, form.cleaned_data["username"])
    except ValueError as error:
        raise ApiError(400, [str(error)]) from None
    response["Cache-Control"] = "no-store"  # the password lives only in this response
    return {"username": login_name, "password": password}
