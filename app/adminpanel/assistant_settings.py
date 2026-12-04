"""Request-free service for the assistant settings page of the admin panel. This file holds the load half
(load_assistant_settings), the save half (save_assistant_settings) and the connection test (test_assistant_connection).
Every call takes a User and plain values, never an HttpRequest. Rights come from adminpanel.rights (the
AssistantSettings ModelAdmin). The form, its fields and its checks come from assistant.forms.AssistantSettingsForm, the
one form the Django admin also uses. The API key is write-only: no payload carries it, and a connection message never
echoes it."""

from typing import Any, Literal, TypedDict

from accounts.models import User
from assistant.catalog import MODELS, PROVIDER_CHOICES
from assistant.check import check_connection
from assistant.forms import AssistantSettingsForm
from assistant.models import AssistantSettings
from django.conf import settings
from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.admin.utils import construct_change_message
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied
from django.db import transaction
from django.http import Http404

from adminpanel.rights import NOT_FOUND_MESSAGE, can
from adminpanel.service import SaveResult

SINGLETON_PK = 1
FORM_FIELDS = ("provider", "proxy_url", "api_key", "model", "timeout")
MASK = "«…»"

AssistantKind = Literal["choice", "password", "text", "number"]


class AssistantField(TypedDict):
    name: str
    label: str
    kind: AssistantKind
    required: bool
    help: str
    choices: list[tuple[str, str]]
    value: str


class ProviderInfo(TypedDict):
    value: str
    label: str
    models: list[str]


class AssistantSettingsOut(TypedDict):
    fields: list[AssistantField]
    has_key: bool
    can_change: bool
    is_new: bool
    providers: list[ProviderInfo]


class ConnectionResult(TypedDict):
    ok: bool
    message: str


def load_assistant_settings(user: User) -> AssistantSettingsOut:
    """The settings page: the four fields, whether a key is stored (never the key itself), the providers with their
    model suggestions. With no row yet the page starts from the .env values, as the Django admin does, and nothing is
    written. A user who may not view the settings gets a 404; one who may not change them gets the same payload with
    can_change False."""
    if not can(user, AssistantSettings, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    row = _row()
    instance = _instance(row)
    form = AssistantSettingsForm(instance=instance)
    return AssistantSettingsOut(
        fields=[_field(name, form) for name in FORM_FIELDS],
        has_key=bool(instance.api_key),
        can_change=can(user, AssistantSettings, "change", row),
        is_new=row is None,
        providers=[
            ProviderInfo(value=value, label=label, models=[model for model, _ in MODELS.get(value, [])])
            for value, label in PROVIDER_CHOICES
        ],
    )


def save_assistant_settings(user: User, values: dict[str, str]) -> SaveResult:
    """Save the settings page. The first save creates the one row (pk 1) and needs the change right only
    (AssistantSettingsAdmin has no add permission). A user who may not view the settings gets a 404, one who may not
    change them a PermissionDenied (403). An invalid form answers ok False and writes nothing. A valid one is saved in
    one transaction with one LogEntry for the saving user; the log names the changed fields but never their values, so
    the key stays out of it. An empty key box keeps the saved key (the form's clean_api_key)."""
    if not can(user, AssistantSettings, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    row = _row()
    if not can(user, AssistantSettings, "change", row):
        raise PermissionDenied
    is_new = row is None

    instance = _instance(row)
    form = AssistantSettingsForm(data=_form_data(values), instance=instance)
    if not form.is_valid():
        return SaveResult(
            ok=False,
            id=None,
            form_errors=[str(message) for message in form.non_field_errors()],
            field_errors={
                name: [str(message) for message in messages]
                for name, messages in form.errors.items()
                if name != NON_FIELD_ERRORS
            },
        )

    with transaction.atomic():
        obj = form.save(commit=False)
        obj.pk = SINGLETON_PK
        obj.save(force_insert=is_new)
        LogEntry.objects.log_actions(
            user.pk,
            [obj],
            ADDITION if is_new else CHANGE,
            construct_change_message(form, None, is_new),
            single_object=True,
        )
    return SaveResult(ok=True, id=obj.pk, form_errors=[], field_errors={})


def test_assistant_connection(user: User, values: dict[str, str]) -> ConnectionResult:
    """Try one tiny call with the values typed in the form (an empty key box means the saved key) and say whether it
    worked. Saves nothing. Needs the change right (a view-only user gets PermissionDenied). The key is masked in the
    message wherever it appears."""
    if not can(user, AssistantSettings, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    if not can(user, AssistantSettings, "change"):
        raise PermissionDenied
    instance = _instance(_row())
    known_key = str(values.get("api_key") or "").strip() or instance.api_key
    form = AssistantSettingsForm(data=_form_data(values), instance=instance)
    if not form.is_valid():
        problems = "; ".join(
            f"{form.fields[name].label}: {' '.join(str(error) for error in errors)}"
            for name, errors in form.errors.items()
            if name in form.fields
        )
        return ConnectionResult(ok=False, message=_mask(problems or "Талбаруудаа шалгана уу.", known_key))
    ok, message = check_connection(form.cleaned_data)
    return ConnectionResult(ok=ok, message=_mask(message, known_key))


def _row() -> AssistantSettings | None:
    return AssistantSettings.objects.filter(pk=SINGLETON_PK).first()


def _instance(row: AssistantSettings | None) -> AssistantSettings:
    """The row, or the unsaved starting values from .env. Mirrors AssistantSettingsAdmin.get_object."""
    if row is not None:
        return row
    return AssistantSettings(
        pk=SINGLETON_PK,
        provider=settings.ASSISTANT_PROVIDER if settings.ASSISTANT_PROVIDER in dict(PROVIDER_CHOICES) else "",
        proxy_url=settings.AI_PROXY_URL,
        api_key=settings.ASSISTANT_API_KEY,
        model=settings.ASSISTANT_MODEL,
        timeout=settings.ASSISTANT_TIMEOUT,
    )


def _form_data(values: dict[str, str]) -> dict[str, Any]:
    """The POST-style data for the form: the form's fields as typed text; names outside the form are ignored."""
    return {name: "" if values.get(name) is None else str(values[name]) for name in FORM_FIELDS}


def _field(name: str, form: AssistantSettingsForm) -> AssistantField:
    bound = form[name]
    field = bound.field
    choices: list[tuple[str, str]] = []
    if name == "provider":
        choices = [(str(value), str(label)) for value, label in field.choices]  # type: ignore[attr-defined]
    kind: AssistantKind
    if name == "provider":
        kind = "choice"
    elif name == "api_key":
        kind = "password"
    elif name == "timeout":
        kind = "number"
    else:
        kind = "text"
    # The key box is write-only: its value is always empty, whatever is stored.
    value = "" if name == "api_key" else str(bound.value() if bound.value() is not None else "")
    return AssistantField(
        name=name,
        label=str(field.label or name),
        kind=kind,
        required=bool(field.required),
        help=str(field.help_text or ""),
        choices=choices,
        value=value,
    )


def _mask(message: str, key: str) -> str:
    """The message with the key replaced, so a provider's error text cannot hand the key back."""
    return message.replace(key, MASK) if key else message
