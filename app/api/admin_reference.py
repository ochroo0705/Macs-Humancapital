"""The reference lists' API under /api/v1/admin-reference: the list of one kind (departments or positions), and the
writes (add, edit, delete) as the React admin screens read them. The rules come from adminpanel.reference; this module
reads the request and presents the answer.

GET /admin-reference/{kind}?q=&active= (the list), POST /admin-reference/{kind} (add, JSON {"name": ..., "active":
...}), POST /admin-reference/{kind}/{pk} (edit, the same body) and POST /admin-reference/{kind}/{pk}/delete.

A kind other than departments or positions is 404. A refused save (an invalid name) answers 200 with ok false and
writes nothing. A delete refused because a row still points at the entry answers 200 with ok false and the row stays.

Every route needs a signed-in user (401 otherwise). A non-staff user is 403 "forbidden" on every route (the shared
staff gate of api.popups, run before any service). A list the user may not see is 404; a visible list the user may
not do the action on is 403 "forbidden". The rights are checked by the services, never here.
"""

from typing import cast

from adminpanel.reference import Kind, delete_reference, list_reference, save_reference
from django.http import HttpRequest
from ninja import Router, Schema
from ninja.security import django_auth

from api.popups import service_errors, staff_user

admin_reference_router = Router(tags=["admin-reference"])


class RefRowOut(Schema):
    id: int
    name: str
    active: bool
    used: bool  # another table points at this entry; it cannot be deleted


class RefListOut(Schema):
    rows: list[RefRowOut]
    can_add: bool
    can_change: bool
    can_delete: bool


class RefSaveIn(Schema):
    name: str
    active: bool


class RefSaveOut(Schema):
    ok: bool
    id: int | None  # the saved entry's pk; None when refused
    form_errors: list[str]
    field_errors: dict[str, list[str]]


class RefDeleteOut(Schema):
    ok: bool
    form_errors: list[str]  # the refusal (the entry is in use), empty when deleted


@admin_reference_router.get("/{kind}", response=RefListOut, auth=django_auth)
def reference_list(request: HttpRequest, kind: str, q: str = "", active: str = "") -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        # The service answers 404 for any kind but departments and positions.
        return list_reference(user, cast(Kind, kind), q=q, active=active)


@admin_reference_router.post("/{kind}", response=RefSaveOut, auth=django_auth)
def reference_add(request: HttpRequest, kind: str, payload: RefSaveIn) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        return save_reference(user, cast(Kind, kind), None, payload.name, payload.active)


@admin_reference_router.post("/{kind}/{pk}", response=RefSaveOut, auth=django_auth)
def reference_edit(request: HttpRequest, kind: str, pk: int, payload: RefSaveIn) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        return save_reference(user, cast(Kind, kind), pk, payload.name, payload.active)


@admin_reference_router.post("/{kind}/{pk}/delete", response=RefDeleteOut, auth=django_auth)
def reference_delete(request: HttpRequest, kind: str, pk: int) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        return delete_reference(user, cast(Kind, kind), pk)
