"""The company settings API under /api/v1/admin-company: the page (every section of the company form, the module
switches, the stored logo's name) and its save, as the React admin screen reads and posts them. The rules come from
adminpanel.company; this module reads the request and presents the answer.

GET /admin-company (the page) answers Cache-Control: no-store. POST /admin-company is one multipart save: `values_json`
is a JSON object of field name -> string, boolean or list of strings; `logo` is an optional file; `logo_clear` removes
the stored logo. A refused save (an invalid form, a logo over 3 MB) answers 200 with ok false and writes nothing.

Every route needs a signed-in user (401 otherwise). A non-staff user is 403 "forbidden" on every route (the Django
admin site's own gate). A user who may not view the settings is 404; a user who may view but not change them is 403
"forbidden" on the save. The rights are checked by the services, never here.
"""

import json
from typing import Literal

from accounts.models import User
from adminpanel.company import load_company, save_company
from adminpanel.rights import can
from django.http import HttpRequest, HttpResponse
from employees.models import CompanySettings
from ninja import File, Form, Router, Schema
from ninja.files import UploadedFile
from ninja.security import django_auth

from api.errors import ApiError
from api.popups import FORBIDDEN, request_user, service_errors

admin_company_router = Router(tags=["admin-company"])

LOGO_MAX_BYTES = 3 * 1024 * 1024  # refused before the file is read; the form's own 2 MB rule applies to ordinary files
_BAD_VALUES = "Хадгалах мэдээлэл буруу байна."  # the same text as the employee writes
_LOGO_TOO_BIG = "Лого файлын хэмжээ 3 МБ-аас хэтэрсэн байна."


class CompanyFieldOut(Schema):
    name: str
    label: str
    kind: Literal["text", "textarea", "number", "url", "checkbox", "choice", "multichoice", "file"]
    required: bool
    help: str
    choices: list[tuple[str, str]]  # (value, label) pairs, as the form lists them
    value: str | bool | list[str]  # checkbox -> bool, multichoice -> list, the rest -> text ("" for a file)
    min: int | None  # a number box's lowest value
    max: int | None  # a number box's highest value


class CompanySectionOut(Schema):
    key: str
    title: str
    description: str
    fields: list[CompanyFieldOut]


class CompanyModuleOut(Schema):
    key: str
    label: str
    description: str
    effects: list[str]
    on: bool


class CompanyFormOut(Schema):
    title: str
    sections: list[CompanySectionOut]
    modules: list[CompanyModuleOut]
    has_logo: bool
    logo_name: str  # the stored file's name only, never its address
    can_change: bool
    is_new: bool  # True while no row exists yet (the page shows the defaults)


class CompanySaveOut(Schema):
    ok: bool
    form_errors: list[str]
    field_errors: dict[str, list[str]]


def _staff(request: HttpRequest) -> User:
    """The Django admin site's own gate: a signed-in user who is not staff has no admin screens at all (403)."""
    user = request_user(request)
    if not user.is_staff:
        raise ApiError(403, [FORBIDDEN], code="forbidden")
    return user


def _values(values_json: str) -> dict[str, str | bool | list[str]]:
    """The JSON object the page posts: every value a string, a boolean or a list of strings. Anything else is a 422."""
    try:
        raw = json.loads(values_json)
    except ValueError:
        raise ApiError(422, [_BAD_VALUES], code="bad_request") from None
    if not isinstance(raw, dict) or not all(_is_value(value) for value in raw.values()):
        raise ApiError(422, [_BAD_VALUES], code="bad_request")
    return raw


def _is_value(value: object) -> bool:
    if isinstance(value, (str, bool)):
        return True
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


@admin_company_router.get("", response=CompanyFormOut, auth=django_auth)
def company_form(request: HttpRequest, response: HttpResponse) -> dict:  # type: ignore[type-arg]
    user = _staff(request)
    with service_errors():
        page = load_company(user)
    response["Cache-Control"] = "no-store"
    return page


@admin_company_router.post("", response=CompanySaveOut, auth=django_auth)
def company_save(
    request: HttpRequest,
    values_json: Form[str],
    logo: File[UploadedFile | None] = None,
    logo_clear: Form[bool] = False,
) -> dict:  # type: ignore[type-arg]
    user = _staff(request)
    values = _values(values_json)
    with service_errors():
        # A logo over 3 MB is refused before it is read. Only a user who may change the settings gets this answer;
        # everyone else goes on to the service, which answers 404 or 403 as it always does.
        if logo is not None and (logo.size or 0) > LOGO_MAX_BYTES and can(user, CompanySettings, "change"):
            return {"ok": False, "form_errors": [], "field_errors": {"letterhead_logo": [_LOGO_TOO_BIG]}}
        result = save_company(user, values, logo, logo_clear)
    return {"ok": result["ok"], "form_errors": result["form_errors"], "field_errors": result["field_errors"]}
