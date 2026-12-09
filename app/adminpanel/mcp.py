"""Request-free service for the MCP token issue screen of the admin panel (issue_mcp_token, load_token_form).
Every call takes a User and plain values, never an HttpRequest. Rights come from adminpanel.rights (the McpToken
rule in adminpanel/rules.py, superuser-only): a user who may not view McpToken gets a 404, one who may view but not add
gets PermissionDenied. The form, its user choices and its checks come from hr_mcp.forms.McpTokenAddForm,
the one form the Django admin also uses. The raw token is returned once, in the issue answer only: it is never written
to the audit log, never logged and never stored (the row keeps its SHA-256 hash and a short prefix)."""

from typing import TypedDict, cast

from accounts.models import User
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied
from django.db import transaction
from django.db.models import QuerySet
from django.forms import ModelChoiceField
from django.http import Http404
from hr_mcp.forms import McpTokenAddForm
from hr_mcp.models import McpToken
from hr_mcp.tokens import issue_token

from adminpanel import audit
from adminpanel.audit import ADDITION
from adminpanel.rights import NOT_FOUND_MESSAGE, can


class UserChoice(TypedDict):
    value: str
    label: str


class TokenFormOut(TypedDict):
    users: list[UserChoice]
    can_add: bool


class IssuedToken(TypedDict):
    ok: bool
    field_errors: dict[str, list[str]]
    form_errors: list[str]
    token: str | None
    prefix: str | None
    id: int | None


def _check_view(user: User) -> None:
    """The MCP screens are hidden (404) from anyone who may not view the model."""
    if not can(user, McpToken, "view"):
        raise Http404(NOT_FOUND_MESSAGE)


def ensure_can_view(user: User) -> None:
    """Raises 404 (Http404) unless the user may view the MCP tokens. The API uses it before answering the plan."""
    _check_view(user)


def check_issue_rights(user: User) -> None:
    """Raises 404 unless the user may view the MCP tokens, and PermissionDenied unless the user may add one. The same
    checks issue_mcp_token makes; the API calls it first so the plan check comes after the rights."""
    _check_view(user)
    if not can(user, McpToken, "add"):
        raise PermissionDenied


def load_token_form(user: User) -> TokenFormOut:
    """The choices for the issue form: the active users, ordered by username as the form's queryset orders them.
    A user without the add right gets no choices and can_add false."""
    _check_view(user)
    can_add = can(user, McpToken, "add")
    if not can_add:
        return TokenFormOut(users=[], can_add=False)
    field = cast("ModelChoiceField[User]", McpTokenAddForm().fields["user"])
    queryset = cast("QuerySet[User]", field.queryset)
    return TokenFormOut(
        users=[UserChoice(value=str(obj.pk), label=field.label_from_instance(obj)) for obj in queryset],
        can_add=True,
    )


def issue_mcp_token(user: User, user_id: int, name: str) -> IssuedToken:
    """Issue one token for the user `user_id` (an active user, through the form) and answer the raw token once.
    A refused form answers its errors and issues nothing. One audit row (ADDITION) is written for the acting user,
    with the token's name as object_repr and no raw value anywhere in it."""
    check_issue_rights(user)
    form = McpTokenAddForm(data={"user": str(user_id), "name": name})
    if not form.is_valid():
        return IssuedToken(
            ok=False,
            field_errors={
                field: [str(message) for message in messages]
                for field, messages in form.errors.items()
                if field != NON_FIELD_ERRORS
            },
            form_errors=[str(message) for message in form.non_field_errors()],
            token=None,
            prefix=None,
            id=None,
        )
    owner: User = form.cleaned_data["user"]
    with transaction.atomic():
        row, raw = issue_token(owner, form.cleaned_data["name"])
        audit.log_action(user, row, ADDITION, audit.change_message(form, added=True))
    return IssuedToken(ok=True, field_errors={}, form_errors=[], token=raw, prefix=row.prefix, id=row.pk)
