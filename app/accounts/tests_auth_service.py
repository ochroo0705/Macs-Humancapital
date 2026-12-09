import secrets

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.backends.db import SessionStore
from django.test import RequestFactory

from accounts import login_throttle
from accounts.auth_service import (
    PASSWORD_CHANGE_EXEMPT_API,
    AuthError,
    SessionState,
    authenticate_user,
    change_password,
    end_session,
    start_session,
)

PASSWORD = secrets.token_urlsafe(16)
NEW_PASSWORD = "Aa1" + secrets.token_urlsafe(12)
WRONG_CREDENTIALS = "Нэвтрэх нэр эсвэл нууц үг буруу байна."


def _request() -> object:
    request = RequestFactory().post("/api/v1/auth/login")
    request.session = SessionStore()
    request.user = AnonymousUser()
    return request


@pytest.fixture
def user(db: None) -> object:
    return get_user_model().objects.create_user("svc-user", password=PASSWORD)


@pytest.fixture
def forced_user(db: None) -> object:
    account = get_user_model().objects.create_user("svc-forced", password=PASSWORD)
    account.must_change_password = True
    account.save(update_fields=["must_change_password"])
    return account


def test_right_credentials_return_the_user(user: object) -> None:
    found = authenticate_user(_request(), "svc-user", PASSWORD)

    assert found.pk == user.pk


def test_start_session_reports_normal_user(user: object) -> None:
    request = _request()
    found = authenticate_user(request, "svc-user", PASSWORD)

    state = start_session(request, found)

    assert state == SessionState(must_change_password=False)
    assert request.session["_auth_user_id"] == str(user.pk)


def test_start_session_reports_forced_change(forced_user: object) -> None:
    request = _request()
    found = authenticate_user(request, "svc-forced", PASSWORD)

    state = start_session(request, found)

    assert state == SessionState(must_change_password=True)


def test_wrong_credentials_raise_auth_error(user: object) -> None:
    with pytest.raises(AuthError) as exc:
        authenticate_user(_request(), "svc-user", "wrong-" + PASSWORD)

    assert exc.value.messages == [WRONG_CREDENTIALS]


def test_locked_account_raises_lock_message(user: object) -> None:
    request = _request()
    for _ in range(login_throttle.USER_LIMIT):
        with pytest.raises(AuthError):
            authenticate_user(request, "svc-user", "wrong-" + PASSWORD)

    with pytest.raises(AuthError) as exc:
        authenticate_user(request, "svc-user", PASSWORD)

    assert exc.value.messages == [login_throttle.LOCK_MESSAGE]


def test_end_session_twice_does_not_raise(user: object) -> None:
    request = _request()
    start_session(request, authenticate_user(request, "svc-user", PASSWORD))

    end_session(request)
    end_session(request)

    assert "_auth_user_id" not in request.session


def test_mismatched_new_passwords_keep_old_password(user: object) -> None:
    request = _request()
    with pytest.raises(AuthError) as exc:
        change_password(request, user, PASSWORD, NEW_PASSWORD, NEW_PASSWORD + "x")

    assert "new_password2" in exc.value.field_errors
    user.refresh_from_db()
    assert user.check_password(PASSWORD) is True


def test_wrong_old_password_is_a_field_error(user: object) -> None:
    with pytest.raises(AuthError) as exc:
        change_password(_request(), user, "wrong-" + PASSWORD, NEW_PASSWORD, NEW_PASSWORD)

    assert "old_password" in exc.value.field_errors
    user.refresh_from_db()
    assert user.check_password(PASSWORD) is True


def test_forced_change_clears_flag(forced_user: object) -> None:
    request = _request()
    start_session(request, authenticate_user(request, "svc-forced", PASSWORD))

    change_password(request, forced_user, "", NEW_PASSWORD, NEW_PASSWORD)

    forced_user.refresh_from_db()
    assert forced_user.must_change_password is False
    assert forced_user.check_password(NEW_PASSWORD) is True


def test_exempt_api_list_names_the_auth_endpoints() -> None:
    for path in ("/api/v1/auth/login", "/api/v1/auth/logout", "/api/v1/auth/password", "/api/v1/auth/csrf"):
        assert path in PASSWORD_CHANGE_EXEMPT_API
    assert "/api/v1/meta" in PASSWORD_CHANGE_EXEMPT_API
