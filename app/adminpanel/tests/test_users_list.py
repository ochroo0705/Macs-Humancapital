"""Users list service for the admin panel: list_users. Rights come from the User ModelAdmin (adminpanel.rights). A
user who may not view users gets a 404, and the list never reveals usernames or emails to them."""

import datetime
from typing import Any

import pytest
from accounts import roles
from accounts.models import User
from django.contrib.auth.models import Group
from django.http import Http404
from django.utils import timezone

from adminpanel.rights import NOT_FOUND_MESSAGE
from adminpanel.users import list_users

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105


def _user(name: str, group: str | None = None, superuser: bool = False, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=staff)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def superuser() -> User:
    return _user("users_list_super", superuser=True)


def _bulk_users(count: int) -> None:
    User.objects.bulk_create(
        [User(username=f"u{i:03d}", first_name="Тест", last_name="Хэрэглэгч") for i in range(count)]
    )


def test_list_orders_by_username_and_pages(superuser: User) -> None:
    _bulk_users(120)
    first = list_users(superuser)
    assert first["total"] == User.objects.count()
    assert first["pages"] == 3
    assert len(first["rows"]) == 50
    assert first["rows"][0]["username"] == "u000"
    assert first["can_add"] is True

    last = list_users(superuser, page=9)
    assert last["page"] == first["pages"]
    assert last["pages"] == first["pages"]
    assert len(last["rows"]) == first["total"] - 100


def test_search_matches_cyrillic_name_case_insensitive(superuser: User) -> None:
    User.objects.create(username="bat_hr", first_name="Бат", last_name="Дорж")
    User.objects.create(username="other", first_name="Сараа", last_name="Дорж")
    out = list_users(superuser, q="  БАТ  ")
    assert out["q"] == "БАТ"
    assert [row["username"] for row in out["rows"]] == ["bat_hr"]


@pytest.mark.parametrize(
    ("username", "first", "last", "email", "query"),
    [
        ("search_user_a", "Сараа", "Дорж", "a@example.com", "сараа"),  # first name, Cyrillic, lower case
        ("search_user_b", "Бат", "Баатар", "b@example.com", "БААТАР"),  # last name, Cyrillic, upper case
        ("search_user_c", "Тест", "Тест", "gantulga.test@example.com", "GANTULGA.TEST"),  # email, Latin, upper case
        ("dorj_hr", "Тест", "Тест", "c@example.com", "DORJ_HR"),  # username, Latin, upper case
    ],
)
def test_search_matches_each_field(
    superuser: User, username: str, first: str, last: str, email: str, query: str
) -> None:
    User.objects.create(username=username, first_name=first, last_name=last, email=email)
    out = list_users(superuser, q=query)
    assert username in [row["username"] for row in out["rows"]]


def test_search_no_match_empty_one_page(superuser: User) -> None:
    out = list_users(superuser, q="zzz-no-such-user")
    assert out["rows"] == []
    assert out["total"] == 0
    assert out["page"] == 1
    assert out["pages"] == 1


def test_roles_are_mongolian_labels(superuser: User) -> None:
    hr = _user("users_list_hr", roles.HR)
    hr.groups.add(Group.objects.get_or_create(name=roles.ADMIN)[0])
    row = next(item for item in list_users(superuser)["rows"] if item["username"] == "users_list_hr")
    assert "Хүний нөөц" in row["roles"]
    assert "Админ" in row["roles"]
    assert "HR" not in row["roles"]
    assert row["roles"] == sorted(row["roles"])


def test_inactive_user_is_listed_with_is_active_false(superuser: User) -> None:
    gone = _user("users_list_gone")
    gone.is_active = False
    gone.save(update_fields=["is_active"])
    row = next(item for item in list_users(superuser)["rows"] if item["username"] == "users_list_gone")
    assert row["is_active"] is False


def test_last_login_is_local_iso_with_offset(superuser: User) -> None:
    stamp = datetime.datetime(2026, 12, 1, 9, 30, tzinfo=datetime.UTC)
    seen = _user("users_list_seen")
    User.objects.filter(pk=seen.pk).update(last_login=stamp)
    row = next(item for item in list_users(superuser)["rows"] if item["username"] == "users_list_seen")
    assert row["last_login"] == timezone.localtime(stamp).isoformat()
    _user("users_list_never")
    never = next(item for item in list_users(superuser)["rows"] if item["username"] == "users_list_never")
    assert never["last_login"] == ""


@pytest.mark.parametrize("staff", [True, False])
def test_hr_cannot_list_users_404(staff: bool) -> None:
    hr = _user("users_list_hr_only", roles.HR, staff=staff)
    with pytest.raises(Http404) as info:
        list_users(hr)
    assert str(info.value) == NOT_FOUND_MESSAGE


def test_non_staff_superuser_cannot_list_users_404() -> None:
    no_staff = _user("users_list_no_staff", superuser=True, staff=False)
    with pytest.raises(Http404) as info:
        list_users(no_staff)
    assert str(info.value) == NOT_FOUND_MESSAGE


def test_list_query_count_fixed(superuser: User, django_assert_max_num_queries: Any) -> None:
    _bulk_users(120)
    for index in range(0, 120, 10):
        user = User.objects.get(username=f"u{index:03d}")
        user.groups.add(Group.objects.get_or_create(name=roles.HR)[0])
    with django_assert_max_num_queries(6):
        out = list_users(superuser, page=1)
    assert len(out["rows"]) == 50


def _link(login: User, superuser: User, given: str, family: str) -> Any:
    from employees.models import ensure_ext
    from leave.tests.conftest import make_employee

    employee = make_employee(superuser, hired=datetime.date(2024, 3, 1))
    employee.given_name, employee.family_name = given, family
    employee.save(update_fields=["given_name", "family_name"])
    ext = ensure_ext(employee)
    ext.user = login
    ext.save(update_fields=["user"])
    return employee


def test_name_is_the_linked_employees_current_name(superuser: User) -> None:
    login = User.objects.create(username="linked_one", first_name="Ганбаатар", last_name="Нямын")
    employee = _link(login, superuser, "Ганбаатар", "Нямын")
    employee.given_name, employee.family_name = "Отгонбаяр", "Бямбын"  # HR renames the employee later
    employee.save(update_fields=["given_name", "family_name"])
    User.objects.create(username="unlinked_one", first_name="Сараа", last_name="Дорж")

    rows = {row["username"]: row for row in list_users(superuser)["rows"]}
    assert rows["linked_one"]["name"] == "Бямбын Отгонбаяр"
    assert rows["unlinked_one"]["name"] == "Дорж Сараа"  # no employee: the account's own name


def test_search_finds_a_login_by_the_employees_current_name(superuser: User) -> None:
    login = User.objects.create(username="renamed_login", first_name="Old", last_name="Name")
    _link(login, superuser, "Отгонбаяр", "Бямбын")
    assert [r["username"] for r in list_users(superuser, q="отгонбаяр")["rows"]] == ["renamed_login"]
