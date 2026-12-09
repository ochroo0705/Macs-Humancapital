"""The review row actions: run_action and export_action (adminpanel.review). Rights come from each model's ModelAdmin
(adminpanel.rights); a row action runs only for a user who holds the right the Django action declares, and each row
written gets one AdminAction row for the acting user."""

import json

import pytest
from accounts.models import User
from assistant.models import HelpExample, Kind, VerifiedQuery, VerifiedStatus
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Model
from django.http import Http404
from django.utils import timezone
from hr_mcp.models import McpToken
from hr_mcp.tokens import issue_token

from adminpanel import audit
from adminpanel.models import CHANGE, AdminAction
from adminpanel.review import export_action, run_action

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
COUNT_SQL = "SELECT COUNT(*) AS N FROM GOV_CHILDREN"
KEY = "leave.record"
QUESTION = "ажилтны мэдээлэл хаана харагдах вэ"


def _user(name: str, superuser: bool = False, perms: tuple[str, ...] = ()) -> User:
    """A staff user (or superuser) with the named permissions, given as "app_label.codename"."""
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=True)
    for dotted in perms:
        app_label, codename = dotted.split(".")
        user.user_permissions.add(Permission.objects.get(codename=codename, content_type__app_label=app_label))
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def reviewer() -> User:
    return _user("review_actions_super", superuser=True)


@pytest.fixture
def proposer() -> User:
    return _user("review_actions_proposer", superuser=True)


@pytest.fixture
def view_only() -> User:
    return _user("review_actions_viewer", perms=("assistant.view_verifiedquery",))


@pytest.fixture
def approve_only() -> User:
    return _user(
        "review_actions_approver",
        perms=("assistant.view_verifiedquery", "assistant.change_verifiedquery"),
    )


def _proposal(proposer: User, status: str = VerifiedStatus.PROPOSED, question: str = "Хүүхдийн тоо") -> VerifiedQuery:
    return VerifiedQuery.objects.create(question=question, sql=COUNT_SQL, proposed_by=proposer, status=status)


def _logs(obj: Model) -> list[AdminAction]:
    content_type = ContentType.objects.get_for_model(type(obj))
    return list(AdminAction.objects.filter(content_type=content_type, object_id=str(obj.pk)))


def test_approve_requires_change_right(view_only: User, proposer: User) -> None:
    row = _proposal(proposer)

    with pytest.raises(PermissionDenied):
        run_action(view_only, "verified-queries", "approve", [row.pk])

    row.refresh_from_db()
    assert row.status == VerifiedStatus.PROPOSED


def test_approve_writes_logentry_per_row(reviewer: User, proposer: User) -> None:
    first = _proposal(proposer, question="Хүүхдийн тоо")
    second = _proposal(proposer, question="Хүүхдийн нас")

    result = run_action(reviewer, "verified-queries", "approve", [first.pk, second.pk])

    assert result == {"done": 2, "skipped": 0, "refused": []}
    for row in (first, second):
        entries = _logs(row)
        assert len(entries) == 1
        assert entries[0].action_flag == CHANGE
        assert entries[0].user_id == reviewer.pk
        assert entries[0].object_repr == str(row)
        assert entries[0].change_message == "Үйлдэл: Зөвшөөрөх"


def test_approve_refused_rows_listed_rest_proceed(reviewer: User, proposer: User) -> None:
    own = _proposal(reviewer, question="Өөрийн асуулт")
    good = _proposal(proposer, question="Хүүхдийн тоо")

    result = run_action(reviewer, "verified-queries", "approve", [own.pk, good.pk])

    assert result["done"] == 1
    assert result["skipped"] == 1
    assert result["refused"] == [f"#{own.pk} (өөрийн саналыг өөрөө батлах боломжгүй)"]
    own.refresh_from_db()
    good.refresh_from_db()
    assert own.status == VerifiedStatus.PROPOSED
    assert good.status == VerifiedStatus.APPROVED
    assert _logs(own) == []
    assert len(_logs(good)) == 1


def test_reject_then_approve_is_skipped(reviewer: User, proposer: User) -> None:
    row = _proposal(proposer)
    run_action(reviewer, "verified-queries", "reject", [row.pk])

    result = run_action(reviewer, "verified-queries", "approve", [row.pk])

    assert result == {"done": 0, "skipped": 0, "refused": []}
    row.refresh_from_db()
    assert row.status == VerifiedStatus.REJECTED


def test_revoke_twice_is_noop(reviewer: User) -> None:
    token, _raw = issue_token(reviewer, "Тест токен")

    first = run_action(reviewer, "mcp-tokens", "revoke", [token.pk])
    token.refresh_from_db()
    first_revoked_at = token.revoked_at
    second = run_action(reviewer, "mcp-tokens", "revoke", [token.pk])

    assert first == {"done": 1, "skipped": 0, "refused": []}
    assert second == {"done": 0, "skipped": 0, "refused": []}
    token.refresh_from_db()
    assert first_revoked_at is not None
    assert token.revoked_at == first_revoked_at  # the first timestamp is kept
    assert len(_logs(token)) == 1


def test_already_approved_row_in_ticked_set_is_not_counted_or_changed(reviewer: User, proposer: User) -> None:
    approved = _proposal(proposer, status=VerifiedStatus.APPROVED, question="Батлагдсан асуулт")
    approved.reviewed_by = reviewer
    approved.reviewed_at = timezone.now()
    approved.save(update_fields=["reviewed_by", "reviewed_at"])
    before = VerifiedQuery.objects.values("status", "reviewed_by_id", "reviewed_at").get(pk=approved.pk)

    result = run_action(reviewer, "verified-queries", "approve", [approved.pk])

    assert result == {"done": 0, "skipped": 0, "refused": []}
    assert VerifiedQuery.objects.values("status", "reviewed_by_id", "reviewed_at").get(pk=approved.pk) == before
    assert _logs(approved) == []


def test_failing_logentry_rolls_the_row_change_back(
    reviewer: User, proposer: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = _proposal(proposer)

    def fail(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("журнал бичигдсэнгүй")

    monkeypatch.setattr(audit, "log_action", fail)
    with pytest.raises(RuntimeError):
        run_action(reviewer, "verified-queries", "reject", [row.pk])

    row.refresh_from_db()
    assert row.status == VerifiedStatus.PROPOSED  # the row save is rolled back with its log row
    assert row.reviewed_by_id is None


def test_ids_over_200_refused(reviewer: User) -> None:
    with pytest.raises(ValidationError):
        run_action(reviewer, "verified-queries", "approve", list(range(1, 202)))


def test_no_ids_refused(reviewer: User) -> None:
    with pytest.raises(ValidationError):
        run_action(reviewer, "verified-queries", "approve", [])


def test_unknown_action_404(reviewer: User) -> None:
    with pytest.raises(Http404):
        run_action(reviewer, "verified-queries", "delete", [1])
    with pytest.raises(Http404):
        run_action(reviewer, "verified-queries", "activate", [1])  # not an action of that list
    with pytest.raises(Http404):
        run_action(reviewer, "no-such-list", "approve", [1])


def test_export_needs_only_view_and_names_file() -> None:
    viewer = _user("review_actions_example_viewer", perms=("assistant.view_helpexample",))
    example = HelpExample.objects.create(question=QUESTION, entry=KEY, active=True, kind=Kind.EXAMPLE)

    name, body = export_action(viewer, "help-examples", [example.pk])

    assert name.startswith("assistant_export_")
    assert name.endswith(".json")
    assert isinstance(body, bytes)
    assert json.loads(body.decode("utf-8"))  # a JSON file
    assert QUESTION.encode("utf-8") in body


def test_inactive_example_export_contains_only_selected(reviewer: User) -> None:
    # The export file holds active corrections only (assistant.review.export_examples): an inactive row is left out
    # even when it is selected, and an active row that is not selected is never in the file.
    chosen = HelpExample.objects.create(question="Сонгосон асуулт", entry=KEY, active=True, kind=Kind.EXAMPLE)
    HelpExample.objects.create(question="Сонгоогүй асуулт", entry=KEY, active=True, kind=Kind.EXAMPLE)
    inactive = HelpExample.objects.create(question="Идэвхгүй асуулт", entry=KEY, active=False, kind=Kind.EXAMPLE)

    _name, body = export_action(reviewer, "help-examples", [chosen.pk])

    assert "Сонгосон асуулт".encode() in body
    assert "Сонгоогүй асуулт".encode() not in body
    _name, inactive_body = export_action(reviewer, "help-examples", [inactive.pk])
    assert "Идэвхгүй асуулт".encode() not in inactive_body


def test_action_not_on_spec_404(reviewer: User) -> None:
    example = HelpExample.objects.create(question=QUESTION, entry=KEY, active=True, kind=Kind.EXAMPLE)

    with pytest.raises(Http404):
        run_action(reviewer, "help-examples", "approve", [example.pk])
    with pytest.raises(Http404):
        run_action(reviewer, "help-examples", "export", [example.pk])


def test_hidden_list_404_for_non_superuser() -> None:
    staff = _user("review_actions_staff", perms=("assistant.view_verifiedquery",))

    with pytest.raises(Http404):
        run_action(staff, "mcp-tokens", "revoke", [1])
    assert McpToken.objects.count() == 0
