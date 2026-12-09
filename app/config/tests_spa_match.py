"""The path matcher for React pages (config/spa_match.py): a React address gives the old app and url-name vocabulary."""

import uuid

import pytest

from config.spa_match import SpaMatch, match_spa_path


@pytest.mark.parametrize(
    ("path", "app", "name", "kwargs"),
    [
        ("/employees/7/", "employees", "detail", {"pk": 7}),
        ("/employees/today/", "employees", "today", {}),
        ("/employees/", "employees", "list", {}),
        ("/employees/slots/12/edit/", "employees", "slot_edit", {"pk": 12}),
        ("/employees/self-forms/4/", "employees", "selfform_show", {"pk": 4}),
        ("/reports/staff-list/", "reports", "report", {"key": "staff-list"}),
        ("/reports/", "reports", "catalogue", {}),
        ("/reports/staff-list/print/", "reports", "print", {"key": "staff-list"}),
        ("/leave/balances/", "leave", "balances", {}),
        ("/leave/calendar/", "leave", "calendar", {}),
        ("/leave/requests/9/", "leave", "request_detail", {"pk": 9}),
        ("/recruitment/vacancies/3/", "recruitment", "vacancy_detail", {"pk": 3}),
        ("/recruitment/candidates/5/", "recruitment", "candidate_detail", {"pk": 5}),
        ("/lists/", "lists", "index", {}),
        ("/lists/meaning/", "lists", "meaning", {}),
        ("/lists/country/", "lists", "list", {"slug": "country"}),
        ("/logs/system/", "logs", "system", {}),
        ("/checklists/mine/", "checklists", "mine", {}),
        ("/assistant/workspace/2/", "assistant", "workspace_tab", {"pk": 2}),
        ("/assistant/saved/8/", "assistant", "saved_page", {"pk": 8}),
        ("/me/", "", "me", {}),
        ("/", "", "home", {}),
    ],
)
def test_each_react_pattern_gives_its_old_app_and_name(
    path: str, app: str, name: str, kwargs: dict[str, object]
) -> None:
    match = match_spa_path(path)
    assert match == SpaMatch(app, name, kwargs)


def test_int_parameter_is_an_int_like_django() -> None:
    match = match_spa_path("/employees/7/")
    assert match is not None
    assert isinstance(match.kwargs["pk"], int)
    assert match.kwargs["pk"] == 7


def test_uuid_parameter_is_a_uuid() -> None:
    token = uuid.uuid4()
    match = match_spa_path(f"/employees/import/{token}/map/")
    assert match == SpaMatch("employees", "import_map", {"pk": token})


def test_slug_parameter_stays_a_string() -> None:
    match = match_spa_path("/reports/staff-list/")
    assert match is not None
    assert match.kwargs == {"key": "staff-list"}
    assert isinstance(match.kwargs["key"], str)


def test_unknown_path_is_none() -> None:
    assert match_spa_path("/no-such-page/") is None
    assert match_spa_path("/employees/abc/") is None
    assert match_spa_path("/employees/7") is None  # the trailing slash is part of the address
    assert match_spa_path("") is None


def test_query_string_and_fragment_are_ignored() -> None:
    assert match_spa_path("/reports/staff-list/?state=working") == SpaMatch(
        "reports", "report", {"key": "staff-list"}
    )
    assert match_spa_path("/employees/7/?from=x#top") == SpaMatch("employees", "detail", {"pk": 7})


def test_malformed_url_is_none() -> None:
    assert match_spa_path("//[") is None


def test_match_exposes_django_style_names() -> None:
    match = match_spa_path("/leave/calendar/")
    assert match is not None
    assert match.app_name == "leave"
    assert match.url_name == "calendar"
