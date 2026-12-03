"""The users editor's API under /api/v1/admin-users: the paged list of users, the form of one user (or the add form),
and the writes (add, edit, temporary password reset, delete) as the React admin screens read them. The rules come from
adminpanel.users; this module reads the request and presents the answer.

GET /admin-users?q=&page= (the list), GET /admin-users/form?pk= (the add form, or the edit form with pk). Responses of
the form are Cache-Control: no-store.

Writes: POST /admin-users (add, JSON as UserInIn), POST /admin-users/{pk} (edit, the same body), POST
/admin-users/{pk}/password (a new temporary password) and POST /admin-users/{pk}/delete. The add and the password
answers carry the temporary password once, so they are Cache-Control: no-store too. A refused save (an invalid form)
answers 200 with ok false and writes nothing.

Every route needs a signed-in user (401 otherwise). A non-staff user is 403 "forbidden" on every route (the Django
admin site's own gate). A user the signed-in user may not see is 404; a visible user the signed-in user may not do the
action on is 403 "forbidden". The rights are checked by the services, never here.
"""

from accounts.models import User
from adminpanel.users import delete_user, list_users, load_user, reset_password, save_user
from django.http import HttpRequest, HttpResponse
from ninja import Router, Schema
from ninja.security import django_auth

from api.admin_roles import PermCardOut
from api.errors import ApiError
from api.popups import FORBIDDEN, request_user, service_errors

admin_users_router = Router(tags=["admin-users"])


class UserRowOut(Schema):
    id: int
    username: str
    name: str
    roles: list[str]
    is_active: bool
    last_login: str  # local ISO time with offset, "" when never signed in


class UserListOut(Schema):
    rows: list[UserRowOut]
    page: int
    pages: int
    total: int
    q: str  # the search text, trimmed
    can_add: bool


class ScopeIO(Schema):
    limited: bool
    branch_ids: list[int]
    department_ids: list[int]
    include_sub_departments: bool
    own_team: bool


class UserRoleOptionOut(Schema):
    id: int
    name: str
    label: str
    permission_ids: list[int]


class NamedOptionOut(Schema):
    id: int
    name: str


class UserFormOut(Schema):
    id: int | None  # the user's pk to send back on edit; None for the add form
    title: str
    username: str
    first_name: str
    last_name: str
    email: str
    is_active: bool
    is_staff: bool
    is_superuser: bool
    group_ids: list[int]
    permission_ids: list[int]
    scope: ScopeIO
    last_login: str
    date_joined: str
    roles: list[UserRoleOptionOut]
    cards: list[PermCardOut]
    branches: list[NamedOptionOut]
    departments: list[NamedOptionOut]
    flags_locked: bool  # the three switches are locked (the last admin, or the user's own account)
    flags_note: str
    can_change: bool
    can_delete: bool
    can_set_superuser: bool
    is_new: bool


class UserInIn(Schema):
    username: str
    first_name: str
    last_name: str
    email: str
    is_active: bool
    is_staff: bool
    is_superuser: bool
    group_ids: list[int]
    permission_ids: list[int]
    scope: ScopeIO


class UserSaveOut(Schema):
    ok: bool
    id: int | None  # the saved user's pk; None when refused
    form_errors: list[str]
    field_errors: dict[str, list[str]]
    temp_password: str | None  # set once, by the add answer only


class PasswordResetOut(Schema):
    ok: bool
    username: str
    temp_password: str  # shown once; the answer is Cache-Control: no-store


class UserOkOut(Schema):
    ok: bool


def _staff(request: HttpRequest) -> User:
    """The Django admin site's own gate: a signed-in user who is not staff has no admin screens at all (403)."""
    user = request_user(request)
    if not user.is_staff:
        raise ApiError(403, [FORBIDDEN], code="forbidden")
    return user


@admin_users_router.get("", response=UserListOut, auth=django_auth)
def users_list(request: HttpRequest, q: str = "", page: int = 1) -> dict:  # type: ignore[type-arg]
    user = _staff(request)
    with service_errors():
        return list_users(user, q=q, page=page)


@admin_users_router.get("/form", response=UserFormOut, auth=django_auth)
def users_form(request: HttpRequest, response: HttpResponse, pk: int | None = None) -> dict:  # type: ignore[type-arg]
    user = _staff(request)
    with service_errors():
        form = load_user(user, pk)
    response["Cache-Control"] = "no-store"
    return form


@admin_users_router.post("", response=UserSaveOut, auth=django_auth)
def user_add(request: HttpRequest, response: HttpResponse, payload: UserInIn) -> dict:  # type: ignore[type-arg]
    user = _staff(request)
    response["Cache-Control"] = "no-store"  # the answer carries the one-time temporary password
    with service_errors():
        return save_user(user, None, payload.model_dump())


@admin_users_router.post("/{pk}", response=UserSaveOut, auth=django_auth)
def user_edit(request: HttpRequest, pk: int, payload: UserInIn) -> dict:  # type: ignore[type-arg]
    user = _staff(request)
    with service_errors():
        return save_user(user, pk, payload.model_dump())


@admin_users_router.post("/{pk}/password", response=PasswordResetOut, auth=django_auth)
def user_password(request: HttpRequest, response: HttpResponse, pk: int) -> dict:  # type: ignore[type-arg]
    user = _staff(request)
    response["Cache-Control"] = "no-store"  # the answer carries the one-time temporary password
    with service_errors():
        return reset_password(user, pk)


@admin_users_router.post("/{pk}/delete", response=UserOkOut, auth=django_auth)
def user_delete(request: HttpRequest, pk: int) -> UserOkOut:
    user = _staff(request)
    with service_errors():
        delete_user(user, pk)
    return UserOkOut(ok=True)
