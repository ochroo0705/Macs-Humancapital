"""The assistant pages of the admin panel under /api/v1/admin-assistant: the assistant settings (the page, its save
and the connection test) and the correction form (the add or edit form of one HelpExample, and its save), as the
React admin screens read them. The rules come from adminpanel.assistant_settings and adminpanel.help_example; this
module reads the request and presents the answer.

GET /admin-assistant/settings (the page), POST /admin-assistant/settings (JSON {values}: one save),
POST /admin-assistant/settings/test (JSON {values}: one tiny call with the typed values; saves nothing).
GET /admin-assistant/examples/form?pk=&source= (the add form, or the edit form with pk),
POST /admin-assistant/examples/save (JSON {pk, values}: one save; pk null adds).

The settings and form answers are Cache-Control: no-store. The API key is write-only: no answer carries it, only
has_key. A refused save (an invalid form) answers 200 with ok false and writes nothing.

Every route needs a signed-in user (401 otherwise). A non-staff user is 403 "forbidden" on every route. A page the user
may not view is 404; a save the user may not do is 403 "forbidden". The rights are checked by the services, never here.
"""

from typing import Literal

from adminpanel.assistant_settings import (
    load_assistant_settings,
    save_assistant_settings,
    test_assistant_connection,
)
from adminpanel.help_example import load_help_example, save_help_example
from django.http import HttpRequest, HttpResponse
from ninja import Router, Schema
from ninja.security import django_auth

from api.admin_panel import AdminFieldOut
from api.popups import service_errors, staff_user

admin_assistant_router = Router(tags=["admin-assistant"])


class AssistantFieldOut(Schema):
    name: str
    label: str
    kind: Literal["choice", "password", "text", "number"]
    required: bool
    help: str
    choices: list[tuple[str, str]]  # (value, label) pairs, as the form lists them
    value: str  # the API key box is always "" (write-only)


class AssistantProviderOut(Schema):
    value: str
    label: str
    models: list[str]


class AssistantSettingsFormOut(Schema):
    fields: list[AssistantFieldOut]
    has_key: bool  # a key is saved; the key itself is never sent
    can_change: bool
    is_new: bool  # True while no row exists yet (the page starts from the .env values)
    providers: list[AssistantProviderOut]


class AssistantValuesIn(Schema):
    values: dict[str, str] = {}  # the form's boxes by field name; a box left empty is ""


class AssistantSaveOut(Schema):
    ok: bool
    id: int | None  # the saved row's pk; None when refused
    form_errors: list[str]
    field_errors: dict[str, list[str]]


class AssistantConnectionOut(Schema):
    ok: bool
    message: str  # the key is masked wherever it would appear


class ExampleReadonlyOut(Schema):
    name_warning: str  # the name warning of the question ("—" when it names no employee)
    asker_entries: str
    source_label: str
    source_id: int | None
    created_by: str
    created_at: str
    changed_at: str


class ExampleFormOut(Schema):
    id: int | None  # the row's pk to send back on save; None for the add form
    title: str
    fields: list[AdminFieldOut]
    readonly: ExampleReadonlyOut
    can_change: bool
    is_new: bool


class ExampleSaveIn(Schema):
    pk: int | None = None  # None adds a row; a pk edits it
    values: dict[str, str | bool] = {}


class ExampleSaveOut(Schema):
    ok: bool
    id: int | None
    form_errors: list[str]
    field_errors: dict[str, list[str]]
    warning: str  # the name warning shown after a save ("—" when the question names no employee)


@admin_assistant_router.get("/settings", response=AssistantSettingsFormOut, auth=django_auth)
def settings_page(request: HttpRequest, response: HttpResponse) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        page = load_assistant_settings(user)
    response["Cache-Control"] = "no-store"
    return page


@admin_assistant_router.post("/settings", response=AssistantSaveOut, auth=django_auth)
def settings_save(request: HttpRequest, response: HttpResponse, payload: AssistantValuesIn) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    response["Cache-Control"] = "no-store"
    with service_errors():
        return save_assistant_settings(user, payload.values)


@admin_assistant_router.post("/settings/test", response=AssistantConnectionOut, auth=django_auth)
def settings_test(request: HttpRequest, response: HttpResponse, payload: AssistantValuesIn) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    response["Cache-Control"] = "no-store"
    with service_errors():
        return test_assistant_connection(user, payload.values)


@admin_assistant_router.get("/examples/form", response=ExampleFormOut, auth=django_auth)
def example_form(
    request: HttpRequest, response: HttpResponse, pk: int | None = None, source: str | None = None
) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        form = load_help_example(user, pk, source)
    response["Cache-Control"] = "no-store"
    return form


@admin_assistant_router.post("/examples/save", response=ExampleSaveOut, auth=django_auth)
def example_save(request: HttpRequest, payload: ExampleSaveIn) -> dict:  # type: ignore[type-arg]
    user = staff_user(request)
    with service_errors():
        return save_help_example(user, payload.pk, payload.values)
