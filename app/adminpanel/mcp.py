"""Request-free service for the MCP token issue screen of the admin panel (issue_mcp_token, load_token_form).
Every call takes a User and plain values, never an HttpRequest. Rights come from adminpanel.rights (the McpToken
ModelAdmin, superuser-only through SuperuserOnlyMixin): a user who may not view McpToken gets a 404, one who may view
but not add gets PermissionDenied. The form, its user choices and its checks come from hr_mcp.admin.McpTokenAddForm,
the one form the Django admin also uses. The raw token is returned once, in the issue answer only: it is never written
to LogEntry, never logged and never stored (the row keeps its SHA-256 hash and a short prefix)."""

from typing import TypedDict, cast

from accounts.models import User
from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.admin.utils import construct_change_message
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied
from django.db import transaction
from django.db.models import QuerySet
from django.forms import ModelChoiceField
from django.http import Http404
from hr_mcp.admin import McpTokenAddForm
from hr_mcp.models import McpToken
from hr_mcp.tokens import issue_token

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
    A refused form answers its errors and issues nothing. One LogEntry ADDITION is written for the acting user,
    with the token's name as object_repr and no raw value anywhere in it."""
    _check_view(user)
    if not can(user, McpToken, "add"):
        raise PermissionDenied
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
        LogEntry.objects.create(
            user_id=user.pk,
            content_type_id=ContentType.objects.get_for_model(McpToken).pk,
            object_id=str(row.pk),
            object_repr=row.name[:200],
            action_flag=ADDITION,
            change_message=construct_change_message(form, [], True),
        )
    return IssuedToken(ok=True, field_errors={}, form_errors=[], token=raw, prefix=row.prefix, id=row.pk)
