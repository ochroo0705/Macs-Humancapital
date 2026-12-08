import pytest
from accounts.models import User
from django.contrib.auth.models import Group
from django.test import Client

from employees.models import ActivityEntry, ActivityKind, Employee
from employees.services import logins

pytestmark = pytest.mark.django_db


def login_as(client: Client, role: str, name: str = "viewer") -> User:
    user = User.objects.create_user(name, password="x-long-pass-123")  # noqa: S106
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)
    return user


def test_create_login_links_user_and_logs(hired: Employee, actor: User) -> None:
    login, password = logins.create_login(hired, "  saraa.b  ", by=actor)
    hired.refresh_from_db()
    assert hired.ext.user == login
    assert login.username == "saraa.b"
    assert login.check_password(password)
    assert login.must_change_password
    assert login.first_name == hired.given_name and login.last_name == hired.family_name
    entry = ActivityEntry.objects.get(employee=hired, kind=ActivityKind.CHANGED, message__startswith="Нэвтрэх эрх")
    assert entry.message == "Нэвтрэх эрх үүсгэсэн: saraa.b"
    assert entry.by == actor
    assert password not in entry.message and password not in str(entry.changes)


@pytest.mark.parametrize("username", ["", "   "])
def test_create_login_refuses_empty(hired: Employee, actor: User, username: str) -> None:
    with pytest.raises(ValueError, match="Нэвтрэх нэрийг бичнэ үү"):
        logins.create_login(hired, username, by=actor)
    hired.refresh_from_db()
    assert hired.ext.user is None


def test_create_login_refuses_taken_username(hired: Employee, actor: User) -> None:
    User.objects.create_user("taken", password="x-long-pass-123")  # noqa: S106
    with pytest.raises(ValueError, match="бүртгэлтэй байна"):
        logins.create_login(hired, "taken", by=actor)
    hired.refresh_from_db()
    assert hired.ext.user is None


def test_create_login_refuses_when_employee_has_login(hired: Employee, actor: User) -> None:
    logins.create_login(hired, "first", by=actor)
    with pytest.raises(ValueError, match="аль хэдийн байна"):
        logins.create_login(hired, "second", by=actor)
    assert not User.objects.filter(username="second").exists()
    assert ActivityEntry.objects.filter(employee=hired, message__startswith="Нэвтрэх эрх").count() == 1


def test_temp_password_format_and_uniqueness() -> None:
    from accounts import passwords

    generated = {passwords.temp_password() for _ in range(200)}
    assert len(generated) == 200
    for password in generated:
        assert len(password) == 10
        assert not set(password) & set("0O1lI")
        assert set(password) <= set(passwords.TEMP_ALPHABET)
