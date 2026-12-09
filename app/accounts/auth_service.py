"""Sign-in, sign-out and password change: the rules the web API (and later any other caller) follows.

The functions take the request as ``object``: Django's authenticate/login/logout need it (for the session and the
login throttle) but this module never reads anything else from it, and it imports no view, admin, messages or
template module. Errors are raised as ``AuthError`` carrying the messages the caller shows the user.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import SetPasswordForm
from django.core.exceptions import NON_FIELD_ERRORS

from accounts import login_throttle
from accounts.models import User
from accounts.password_change import finish_password_change, form_class_for

WRONG_CREDENTIALS = "Нэвтрэх нэр эсвэл нууц үг буруу байна."

# Paths a user with a temporary password may still call. The middleware (accounts/middleware.py) matches these
# exactly, and every path that starts with the prefix below, so the sign-in flow keeps working.
PASSWORD_CHANGE_EXEMPT_API_PREFIXES: tuple[str, ...] = ("/api/v1/auth/",)
PASSWORD_CHANGE_EXEMPT_API: tuple[str, ...] = (
    "/api/v1/auth/login",
    "/api/v1/auth/logout",
    "/api/v1/auth/password",
    "/api/v1/auth/csrf",
    "/api/v1/meta",
    "/api/v1/meta/",
)


class AuthError(Exception):
    """A rule was broken. ``messages`` are the form-level texts; ``field_errors`` maps a field to its texts."""

    def __init__(self, messages: list[str], field_errors: dict[str, list[str]] | None = None) -> None:
        super().__init__(messages)
        self.messages = messages
        self.field_errors: dict[str, list[str]] = field_errors or {}


@dataclass(frozen=True)
class SessionState:
    must_change_password: bool


def authenticate_user(request: object, username: str, password: str) -> User:
    """Return the user for good credentials; raise AuthError with the wrong-credentials or lock message otherwise.

    authenticate() keeps the login throttle and the audit signals in play (accounts/backends.py, signals.py).
    """
    user = authenticate(request, username=username, password=password)  # type: ignore[arg-type]
    if user is None:
        if login_throttle.is_locked(request, username):  # type: ignore[arg-type]
            raise AuthError([login_throttle.LOCK_MESSAGE])
        raise AuthError([WRONG_CREDENTIALS])
    assert isinstance(user, User)
    return user


def start_session(request: object, user: User) -> SessionState:
    """Log the user in on this request and say whether they must change their password first."""
    login(request, user)  # type: ignore[arg-type]
    return SessionState(must_change_password=bool(getattr(user, "must_change_password", False)))


def end_session(request: object) -> None:
    """Log out. Safe to call twice, and with no session."""
    logout(request)  # type: ignore[arg-type]


def change_password(request: object, user: User, old: str, new1: str, new2: str) -> None:
    """Change the password the same way the web form does; raise AuthError with the field messages if it fails.

    A temporary password is replaced without the old one (NewPasswordForm); a normal change needs it.
    """
    form: SetPasswordForm[Any] = form_class_for(user)(
        user, data={"old_password": old, "new_password1": new1, "new_password2": new2}
    )
    if not form.is_valid():
        raise AuthError(*_form_messages(form.errors))
    form.save()
    finish_password_change(request, user)  # type: ignore[arg-type]


def _form_messages(errors: Mapping[str, Any]) -> tuple[list[str], dict[str, list[str]]]:
    form_errors: list[str] = []
    field_errors: dict[str, list[str]] = {}
    for name, messages in errors.items():
        if name == NON_FIELD_ERRORS:
            form_errors.extend(str(m) for m in messages)
        else:
            field_errors[name] = [str(m) for m in messages]
    return form_errors, field_errors


__all__ = [
    "PASSWORD_CHANGE_EXEMPT_API",
    "PASSWORD_CHANGE_EXEMPT_API_PREFIXES",
    "WRONG_CREDENTIALS",
    "AuthError",
    "SessionState",
    "authenticate_user",
    "change_password",
    "end_session",
    "start_session",
]
