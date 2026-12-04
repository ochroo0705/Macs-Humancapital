"""The role editor's API under /api/v1/admin-roles: the list of role groups, the form of one role (or the add form),
and the writes (add, edit, delete) as the React admin screens read them. The rules come from adminpanel.roles;
this module reads the request and presents the answer.

GET /admin-roles (the list), GET /admin-roles/form?pk= (the add form, or the edit form with pk). Responses of the
form are Cache-Control: no-store.

Writes: POST /admin-roles (add, JSON {"name": ..., "permission_ids": [...]}), POST /admin-roles/{pk} (edit, the
same body) and POST /admin-roles/{pk}/delete. A refused save (an invalid form) answers 200 with ok false and writes
nothing.

Every route needs a signed-in user (401 otherwise). A non-staff user is 403 "forbidden" on every route (the Django
admin site's own gate). A role the user may not see is 404; a visible role the user may not do the action on is 403
"forbidden". The rights are checked by the services, never here.
"""

from accounts.models import User
from adminpanel.roles import delete_role, list_roles, load_role, save_role
from django.http import HttpRequest, HttpResponse
from ninja import Router, Schema
from ninja.security import django_auth

from api.errors import ApiError
from api.popups import FORBIDDEN, request_user, service_errors

admin_roles_router = Router(tags=["admin-roles"])


class PermItemOut(Schema):
    id: int
    label: str
    help: str = ""  # one line on what the permission allows


class PermCardOut(Schema):
    label: str
    items: list[PermItemOut]


class RoleRowOut(Schema):
    id: int
    name: str
    label: str
    permission_count: int
    user_count: int
    builtin: bool  # a built-in role: its permissions can change, its name cannot, and it cannot be deleted


class RoleListOut(Schema):
    rows: list[RoleRowOut]
    can_add: bool


class RoleFormOut(Schema):
    id: int | None  # the role's pk to send back on edit; None for the add form
    name: str
    label: str
    permission_ids: list[int]
    cards: list[PermCardOut]
    builtin: bool
    user_count: int
    can_change: bool
    can_delete: bool
    is_new: bool


class RoleSaveIn(Schema):
    name: str
    permission_ids: list[int]


class RoleSaveOut(Schema):
    ok: bool
    id: int | None  # the saved role's pk; None when refused
    form_errors: list[str]
    field_errors: dict[str, list[str]]


class RoleOkOut(Schema):
    ok: bool


def _staff(request: HttpRequest) -> User:
    """The Django admin site's own gate: a signed-in user who is not staff has no admin screens at all (403)."""
    user = request_user(request)
    if not user.is_staff:
        raise ApiError(403, [FORBIDDEN], code="forbidden")
    return user


@admin_roles_router.get("", response=RoleListOut, auth=django_auth)
def roles_list(request: HttpRequest) -> dict:  # type: ignore[type-arg]
    user = _staff(request)
    with service_errors():
        return list_roles(user)


@admin_roles_router.get("/form", response=RoleFormOut, auth=django_auth)
def roles_form(request: HttpRequest, response: HttpResponse, pk: int | None = None) -> dict:  # type: ignore[type-arg]
    user = _staff(request)
    with service_errors():
        form = load_role(user, pk)
    response["Cache-Control"] = "no-store"
    return form


@admin_roles_router.post("", response=RoleSaveOut, auth=django_auth)
def role_add(request: HttpRequest, payload: RoleSaveIn) -> dict:  # type: ignore[type-arg]
    user = _staff(request)
    with service_errors():
        return save_role(user, None, payload.name, payload.permission_ids)


@admin_roles_router.post("/{pk}", response=RoleSaveOut, auth=django_auth)
def role_edit(request: HttpRequest, pk: int, payload: RoleSaveIn) -> dict:  # type: ignore[type-arg]
    user = _staff(request)
    with service_errors():
        return save_role(user, pk, payload.name, payload.permission_ids)


@admin_roles_router.post("/{pk}/delete", response=RoleOkOut, auth=django_auth)
def role_delete(request: HttpRequest, pk: int) -> RoleOkOut:
    user = _staff(request)
    with service_errors():
        delete_role(user, pk)
    return RoleOkOut(ok=True)
