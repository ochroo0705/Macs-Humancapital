"""Tests for the request-free review rules and action cores in assistant/review.py (step 7d, task 1).

The Django admin imports the same rules back, so both names must be one object. The action cores return an
ActionResult and never a Django message. Rows are written on PostgreSQL (the test database).
"""

import json
from collections.abc import Callable
from datetime import date

import pytest
from accounts.models import User
from django.utils import timezone

from assistant import admin, review
from assistant.learning import DUPLICATE
from assistant.models import HelpExample, Kind, VerifiedQuery, VerifiedStatus

pytestmark = pytest.mark.django_db

COUNT_SQL = "SELECT COUNT(*) AS N FROM GOV_CHILDREN"
KEY = "leave.record"
QUESTION = "ажилтны мэдээлэл хаана харагдах вэ"


def _proposal(proposer: User, status: str = VerifiedStatus.PROPOSED, question: str = "Хүүхдийн тоо") -> VerifiedQuery:
    return VerifiedQuery.objects.create(question=question, sql=COUNT_SQL, proposed_by=proposer, status=status)


def test_rules_are_one_object() -> None:
    assert admin._names_a_person is review.names_a_person
    assert admin._approval_check is review.approval_check
    assert admin._name_message is review.name_warning_text


def test_approve_rows_counts(role_user: Callable[[str], User]) -> None:
    proposer = role_user("hr")
    reviewer = role_user("hr")
    row = _proposal(proposer)

    result = review.approve_rows(reviewer, [row.pk])

    assert result == {"done": 1, "skipped": 0, "refused": []}
    row.refresh_from_db()
    assert row.status == VerifiedStatus.APPROVED
    assert row.reviewed_by_id == reviewer.pk


def test_approve_own_proposal_refused(role_user: Callable[[str], User]) -> None:
    proposer = role_user("hr")
    row = _proposal(proposer)

    result = review.approve_rows(proposer, [row.pk])

    assert result == {"done": 0, "skipped": 1, "refused": [f"#{row.pk} (өөрийн саналыг өөрөө батлах боломжгүй)"]}
    row.refresh_from_db()
    assert row.status == VerifiedStatus.PROPOSED


def test_reject_rows_only_proposed(role_user: Callable[[str], User]) -> None:
    proposer = role_user("hr")
    reviewer = role_user("hr")
    waiting = _proposal(proposer)
    approved = _proposal(proposer, status=VerifiedStatus.APPROVED, question="Өөр асуулт")

    result = review.reject_rows(reviewer, [waiting.pk, approved.pk])

    assert result == {"done": 1, "skipped": 0, "refused": []}
    waiting.refresh_from_db()
    approved.refresh_from_db()
    assert waiting.status == VerifiedStatus.REJECTED
    assert approved.status == VerifiedStatus.APPROVED


def test_activate_skips_failing_check() -> None:
    active = HelpExample.objects.create(question=QUESTION, entry=KEY, active=True)
    inactive = HelpExample.objects.create(question=QUESTION, entry=KEY, active=False)

    result = review.activate_examples([inactive.pk])

    assert result == {"done": 0, "skipped": 1, "refused": [f"«{QUESTION}» ({DUPLICATE})"]}
    inactive.refresh_from_db()
    assert inactive.active is False
    assert active.active is True


def test_deactivate_counts_only_active() -> None:
    on = HelpExample.objects.create(question="Нэгдүгээр асуулт", entry=KEY, active=True)
    off = HelpExample.objects.create(question="Хоёрдугаар асуулт", entry=KEY, active=False)

    result = review.deactivate_examples([on.pk, off.pk])

    assert result == {"done": 1, "skipped": 0, "refused": []}
    on.refresh_from_db()
    assert on.active is False


def test_export_examples_name_and_body() -> None:
    row = HelpExample.objects.create(question="Экспортын асуулт", entry=KEY, active=True, kind=Kind.EXAMPLE)

    name, body = review.export_examples([row.pk])

    assert name == f"assistant_export_{timezone.localdate():%Y-%m-%d}.json"
    assert json.loads(body)["examples"] == [{"question": "Экспортын асуулт", "entry": KEY, "expected": ""}]
    assert date.fromisoformat(name[len("assistant_export_") : -len(".json")])
