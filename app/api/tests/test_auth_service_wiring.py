import secrets

from accounts import login_throttle
from django.contrib.auth import get_user_model
from django.test import Client

PASSWORD = secrets.token_urlsafe(16)
NEW_PASSWORD = "Aa1" + secrets.token_urlsafe(12)
WRONG_CREDENTIALS = "Нэвтрэх нэр эсвэл нууц үг буруу байна."


def _token(client: Client) -> str:
    return client.get("/api/v1/auth/csrf").json()["token"]


def test_login_ok_body_unchanged(db: None) -> None:
    get_user_model().objects.create_user("wire-user", password=PASSWORD)
    client = Client(enforce_csrf_checks=True)
    token = _token(client)

    response = client.post(
        "/api/v1/auth/login",
        {"username": "wire-user", "password": PASSWORD},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["must_change_password"] is False
    assert body["csrf"] != token
    assert "_auth_user_id" in client.session


def test_login_wrong_password_body_unchanged(db: None) -> None:
    get_user_model().objects.create_user("wire-user", password=PASSWORD)
    client = Client()

    response = client.post(
        "/api/v1/auth/login",
        {"username": "wire-user", "password": "wrong-" + PASSWORD},
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json()["form_errors"] == [WRONG_CREDENTIALS]
    assert response.json()["field_errors"] == {}


def test_login_locked_body_unchanged(db: None) -> None:
    get_user_model().objects.create_user("wire-user", password=PASSWORD)
    client = Client()
    bad = {"username": "wire-user", "password": "wrong-" + PASSWORD}
    for _ in range(login_throttle.USER_LIMIT):
        client.post("/api/v1/auth/login", bad, content_type="application/json")

    response = client.post(
        "/api/v1/auth/login",
        {"username": "wire-user", "password": PASSWORD},
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json()["form_errors"] == [login_throttle.LOCK_MESSAGE]


def test_logout_with_token_is_204(db: None) -> None:
    user = get_user_model().objects.create_user("wire-user", password=PASSWORD)
    client = Client(enforce_csrf_checks=True)
    client.force_login(user)

    response = client.post("/api/v1/auth/logout", HTTP_X_CSRFTOKEN=_token(client))

    assert response.status_code == 204
    assert "_auth_user_id" not in client.session


def test_logout_stale_token_is_json_never_html(db: None) -> None:
    user = get_user_model().objects.create_user("wire-user", password=PASSWORD)
    client = Client(enforce_csrf_checks=True)
    client.force_login(user)

    response = client.post("/api/v1/auth/logout", HTTP_X_CSRFTOKEN="stale-token")

    assert response.status_code in (204, 403)
    if response.status_code == 403:
        assert response["Content-Type"].startswith("application/json")


def test_password_change_ok_is_204(db: None) -> None:
    user = get_user_model().objects.create_user("wire-user", password=PASSWORD)
    client = Client(enforce_csrf_checks=True)
    client.force_login(user)

    response = client.post(
        "/api/v1/auth/password",
        {"old_password": PASSWORD, "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=_token(client),
    )

    assert response.status_code == 204
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD) is True


def test_password_change_mismatch_body_unchanged(db: None) -> None:
    user = get_user_model().objects.create_user("wire-user", password=PASSWORD)
    client = Client(enforce_csrf_checks=True)
    client.force_login(user)

    response = client.post(
        "/api/v1/auth/password",
        {"old_password": PASSWORD, "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD + "x"},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=_token(client),
    )

    assert response.status_code == 400
    assert "new_password2" in response.json()["field_errors"]
    user.refresh_from_db()
    assert user.check_password(PASSWORD) is True
