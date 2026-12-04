"""The review list service: review_list. Rights come from each model's ModelAdmin (adminpanel.rights). Non-superuser
MCP screens are hidden (404), a view-only user sees rows but no actions, unknown filters and values never fail."""

import pytest
from accounts import roles
from accounts.models import User
from assistant import learning
from assistant.models import HelpExample, HelpQuestion, Kind, VerifiedQuery, VerifiedStatus
from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.http import Http404
from django.test.utils import CaptureQueriesContext
from hr_mcp.tokens import issue_token

from adminpanel.registry import REVIEW
from adminpanel.review import review_list

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
SIX_REVIEW_SLUGS = {
    "help-questions",
    "help-examples",
    "verified-queries",
    "saved-tables",
    "mcp-tokens",
    "mcp-calls",
}


def _user(name: str, group: str | None = None, superuser: bool = False, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=staff)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def superuser() -> User:
    return _user("review_list_super", superuser=True)


@pytest.fixture
def view_only() -> User:
    user = _user("review_list_viewer")
    permission = Permission.objects.get(codename="view_verifiedquery", content_type__app_label="assistant")
    user.user_permissions.add(permission)
    return User.objects.get(pk=user.pk)


def _cell(out: dict, row: dict, name: str) -> str:
    """The text of one named column in one row of a review list."""
    index = [column["name"] for column in out["columns"]].index(name)
    return row["cells"][index]


def test_registry_has_six_review_slugs() -> None:
    assert set(REVIEW) == SIX_REVIEW_SLUGS


def test_view_only_user_sees_no_actions(view_only: User) -> None:
    VerifiedQuery.objects.create(question="Цалин", sql="SELECT 1", status=VerifiedStatus.PROPOSED)
    out = review_list(view_only, "verified-queries")
    assert out["actions"] == []
    assert len(out["rows"]) == 1


def test_change_right_user_sees_approve_and_reject() -> None:
    user = _user("review_list_changer")
    user.user_permissions.add(
        Permission.objects.get(codename="view_verifiedquery", content_type__app_label="assistant"),
        Permission.objects.get(codename="change_verifiedquery", content_type__app_label="assistant"),
    )
    user = User.objects.get(pk=user.pk)
    out = review_list(user, "verified-queries")
    assert [action["name"] for action in out["actions"]] == ["approve", "reject"]


def test_help_examples_list_offers_add_to_user_with_add_right(superuser: User) -> None:
    assert review_list(superuser, "help-examples")["can_add"] is True
    assert review_list(superuser, "help-questions")["can_add"] is True
    assert review_list(superuser, "verified-queries")["can_add"] is False


def test_nul_characters_in_q_and_filter_values_do_not_fail(superuser: User) -> None:
    HelpQuestion.objects.create(question="Цалин", outcome="answered")
    out = review_list(superuser, "help-questions", q="\x00Цалин\x00", filter_values={"outcome": "answered\x00"})
    assert out["total"] == 1
    assert out["q"] == "Цалин"
    assert out["filter_values"] == {"outcome": "answered"}


def test_non_superuser_404_for_mcp_slugs() -> None:
    staff = _user("review_list_admin", roles.ADMIN)
    with pytest.raises(Http404):
        review_list(staff, "mcp-tokens")
    with pytest.raises(Http404):
        review_list(staff, "mcp-calls")


def test_filter_status_proposed(superuser: User) -> None:
    VerifiedQuery.objects.create(question="a", sql="SELECT 1", status=VerifiedStatus.PROPOSED)
    VerifiedQuery.objects.create(question="b", sql="SELECT 1", status=VerifiedStatus.APPROVED)
    out = review_list(superuser, "verified-queries", filter_values={"status": VerifiedStatus.PROPOSED})
    assert out["total"] == 1
    assert out["rows"][0]["id"] == VerifiedQuery.objects.get(question="a").pk


def test_unknown_filter_value_is_empty_not_error(superuser: User) -> None:
    VerifiedQuery.objects.create(question="a", sql="SELECT 1", status=VerifiedStatus.PROPOSED)
    empty = review_list(superuser, "verified-queries", filter_values={"status": "nope"})
    assert empty["total"] == 0
    assert empty["rows"] == []
    ignored = review_list(superuser, "verified-queries", filter_values={"no-such-filter": "x"})
    assert ignored["total"] == 1


def test_search_question_contains(superuser: User) -> None:
    HelpQuestion.objects.create(question="Цалингийн жагсаалт", outcome="answered")
    HelpQuestion.objects.create(question="Ээлжийн амралт", outcome="answered")
    out = review_list(superuser, "help-questions", q="Цалин")
    assert out["total"] == 1
    assert out["q"] == "Цалин"


def test_paging_50_and_keeps_filters(superuser: User) -> None:
    HelpQuestion.objects.bulk_create(
        [HelpQuestion(question=f"Асуулт {i}", outcome="answered") for i in range(60)]
        + [HelpQuestion(question=f"Үгүй {i}", outcome="none") for i in range(10)]
    )
    first = review_list(superuser, "help-questions", filter_values={"outcome": "answered"})
    assert first["total"] == 60
    assert first["pages"] == 2
    assert len(first["rows"]) == 50
    assert first["filter_values"] == {"outcome": "answered"}
    second = review_list(superuser, "help-questions", filter_values={"outcome": "answered"}, page=2)
    assert second["page"] == 2
    assert len(second["rows"]) == 10
    assert second["filter_values"] == {"outcome": "answered"}


def test_query_count_fixed(superuser: User) -> None:
    HelpQuestion.objects.bulk_create([HelpQuestion(question=f"Асуулт {i}", outcome="answered") for i in range(50)])
    with CaptureQueriesContext(connection) as context:
        out = review_list(superuser, "help-questions")
    assert len(out["rows"]) == 50
    assert len(context.captured_queries) <= 8


def test_help_question_name_flag_and_corrected(superuser: User, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(learning, "employee_names", lambda: {learning.fold("Бат")})
    named = HelpQuestion.objects.create(question="Бат цалин", outcome="answered")
    corrected = HelpQuestion.objects.create(question="Ээлжийн амралт", outcome="answered")
    HelpExample.objects.create(question="Ээлжийн амралт", source=corrected, active=True, kind=Kind.EXAMPLE)
    out = review_list(superuser, "help-questions")
    rows = {row["id"]: row for row in out["rows"]}
    assert _cell(out, rows[named.pk], "name_flag") == "⚠ Нэр"
    assert _cell(out, rows[named.pk], "corrected") == "Үгүй"
    assert _cell(out, rows[corrected.pk], "name_flag") == ""
    assert _cell(out, rows[corrected.pk], "corrected") == "Тийм"


def test_token_list_has_prefix_only(superuser: User) -> None:
    owner = _user("review_list_owner", roles.ADMIN)
    row, raw = issue_token(owner, "Claude Desktop")
    out = review_list(superuser, "mcp-tokens")
    assert _cell(out, out["rows"][0], "prefix") == row.prefix
    payload = repr(out)
    assert row.token_hash not in payload
    assert raw not in payload
