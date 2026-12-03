"""The admin panel's API under /api/v1/admin-panel: the home (the tile groups and the user's recent actions), one
model's list, the form of one record (or the add form) and the writes (add, edit, delete), as the React admin shell
reads them. Rules are in adminpanel.home and adminpanel.service; this module reads the request and presents the answer.

GET /admin-panel (the home), GET /admin-panel/{slug}?q=&page= (one list), GET /admin-panel/{slug}/form?pk= (the add
form, or the edit form with pk).

Writes: POST /admin-panel/{slug} (add, JSON {"values": {...}}), POST /admin-panel/{slug}/{pk} (edit, the same body) and
POST /admin-panel/{slug}/{pk}/delete. A refused write (an invalid form) answers 200 with ok false and writes nothing.

Every route needs a signed-in user (401 otherwise). A model the user may not see is 404; a visible model the user
may not do the action on is 403 "forbidden". The rights are checked by the services, never here.
"""

from typing import Literal

from adminpanel.fields import Kind
from adminpanel.home import home_page
from adminpanel.service import delete_row, list_page, load_form, save_form
from django.http import HttpRequest
from ninja import Router, Schema
from ninja.security import django_auth
from pydantic import field_validator

from api.errors import ApiError
from api.popups import FORBIDDEN, request_user, service_errors

admin_panel_router = Router(tags=["admin-panel"])


class AdminTileOut(Schema):
    label: str
    count: int | None  # None for a model the admin panel does not cover (it links to Django admin)
    url: str
    external: bool


class AdminGroupOut(Schema):
    label: str
    tiles: list[AdminTileOut]


class AdminRecentItemOut(Schema):
    time: str  # local ISO time with offset
    text: str
    action: Literal["add", "change", "delete"]
    url: str | None  # the covered screen, when the object still exists


class AdminRecentDayOut(Schema):
    day: str  # local YYYY-MM-DD
    items: list[AdminRecentItemOut]


class AdminHomeOut(Schema):
    groups: list[AdminGroupOut]
    recent: list[AdminRecentDayOut]


class AdminColumnOut(Schema):
    name: str
    label: str
    kind: Kind


class AdminRowOut(Schema):
    id: int
    cells: list[str]


class AdminListOut(Schema):
    slug: str
    label: str
    columns: list[AdminColumnOut]
    rows: list[AdminRowOut]
    page: int
    pages: int
    total: int
    q: str  # the search text, trimmed
    can_add: bool
    can_change: bool
    searchable: bool  # the model has search fields (the search box shows)


class AdminChoiceOut(Schema):
    value: str
    label: str


class AdminFieldOut(Schema):
    name: str
    label: str
    kind: Kind
    required: bool
    help: str
    choices: list[AdminChoiceOut]  # [] unless kind is choice; the blank choice first when there is one
    value: str  # the value as text: JSON pretty-printed, checkboxes "true"/"false", dates ISO
    readonly: bool

    @field_validator("choices", mode="before")
    @classmethod
    def _choice_objects(cls, choices: object) -> object:
        """The service gives (value, label) pairs; the API sends objects. Converted here only, not in the service."""
        if isinstance(choices, list):
            return [
                {"value": pair[0], "label": pair[1]} if isinstance(pair, tuple | list) else pair for pair in choices
            ]
        return choices


class AdminFormOut(Schema):
    id: int | None  # the row's pk to send back on edit; None for the add form
    title: str
    fields: list[AdminFieldOut]
    can_change: bool
    can_delete: bool
    is_new: bool


class AdminValuesIn(Schema):
    values: dict[str, str] = {}  # the form's boxes by field name; a box left empty is ""


class AdminSaveOut(Schema):
    ok: bool
    id: int | None  # the saved row's pk; None when refused
    form_errors: list[str]
    field_errors: dict[str, list[str]]


class AdminOkOut(Schema):
    ok: bool


@admin_panel_router.get("", response=AdminHomeOut, auth=django_auth)
def admin_home(request: HttpRequest) -> dict:  # type: ignore[type-arg]
    user = request_user(request)
    if not user.is_staff:  # the Django admin site's own gate: a signed-in user who is not staff has no panel at all
        raise ApiError(403, [FORBIDDEN], code="forbidden")
    return home_page(user)


@admin_panel_router.get("/{slug}", response=AdminListOut, auth=django_auth)
def admin_list(request: HttpRequest, slug: str, q: str = "", page: int = 1) -> dict:  # type: ignore[type-arg]
    with service_errors():
        return list_page(request_user(request), slug, q=q, page=page)


@admin_panel_router.get("/{slug}/form", response=AdminFormOut, auth=django_auth)
def admin_form(request: HttpRequest, slug: str, pk: int | None = None) -> dict:  # type: ignore[type-arg]
    with service_errors():
        return load_form(request_user(request), slug, pk)


@admin_panel_router.post("/{slug}", response=AdminSaveOut, auth=django_auth)
def admin_add(request: HttpRequest, slug: str, payload: AdminValuesIn) -> dict:  # type: ignore[type-arg]
    with service_errors():
        return save_form(request_user(request), slug, None, payload.values)


@admin_panel_router.post("/{slug}/{pk}", response=AdminSaveOut, auth=django_auth)
def admin_edit(request: HttpRequest, slug: str, pk: int, payload: AdminValuesIn) -> dict:  # type: ignore[type-arg]
    with service_errors():
        return save_form(request_user(request), slug, pk, payload.values)


@admin_panel_router.post("/{slug}/{pk}/delete", response=AdminOkOut, auth=django_auth)
def admin_delete(request: HttpRequest, slug: str, pk: int) -> AdminOkOut:
    with service_errors():
        delete_row(request_user(request), slug, pk)
    return AdminOkOut(ok=True)
