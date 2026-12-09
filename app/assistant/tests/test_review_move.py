"""Tests for the request-free review rules and action cores in assistant/review.py (step 7d, task 1).

The action cores return an
ActionResult and never a Django message. Rows are written on PostgreSQL (the test database).
"""

import json
from collections.abc import Callable
from datetime import date

import pytest
from accounts.models import User
from django.utils import timezone

from assistant import review
from assistant.learning import DUPLICATE
from assistant.models import HelpExample, Kind, VerifiedQuery, VerifiedStatus

pytestmark = pytest.mark.django_db

COUNT_SQL = "SELECT COUNT(*) AS N FROM GOV_CHILDREN"
KEY = "leave.record"
QUESTION = "ажилтны мэдээлэл хаана харагдах вэ"


def _proposal(proposer: User, status: str = VerifiedStatus.PROPOSED, question: str = "Хүүхдийн тоо") -> VerifiedQuery:
    return VerifiedQuery.objects.create(question=question, sql=COUNT_SQL, proposed_by=proposer, status=status)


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


# --- approve_rows: each refusal branch of approval_check, and the literals that must still pass ---

GOV_CHILDREN_COUNT = "SELECT COUNT(*) AS N FROM GOV_CHILDREN WHERE {where}"


def test_approve_refuses_a_question_that_names_an_employee(role_user: Callable[[str], User]) -> None:
    from employees.models import Employee

    Employee.objects.create(given_name="Бат", family_name="Дорж")
    proposer = role_user("hr")
    reviewer = role_user("hr")
    row = _proposal(proposer, question="Бат хэдэн хүүхэдтэй вэ")

    result = review.approve_rows(reviewer, [row.pk])

    assert result == {"done": 0, "skipped": 1, "refused": [f"#{row.pk} (асуултад ажилтны нэр байна)"]}


def test_approve_refuses_when_the_proposer_lost_the_catalogue(role_user: Callable[[str], User]) -> None:
    # A user with no personal-data right has no GOV_CHILDREN in the catalogue: the SQL fails for the proposer.
    proposer = role_user("none")
    reviewer = role_user("hr")
    row = _proposal(proposer)

    result = review.approve_rows(reviewer, [row.pk])

    assert result == {"done": 0, "skipped": 1, "refused": [f"#{row.pk} (SQL одоо шалгалтад тэнцэхгүй байна)"]}


def test_approve_refuses_a_proposal_with_no_proposer(role_user: Callable[[str], User]) -> None:
    reviewer = role_user("hr")
    row = VerifiedQuery.objects.create(question="Хүүхдийн тоо", sql=COUNT_SQL, proposed_by=None)

    result = review.approve_rows(reviewer, [row.pk])

    assert result == {"done": 0, "skipped": 1, "refused": [f"#{row.pk} (санал болгосон хүн байхгүй)"]}


def test_approve_refuses_sql_that_names_a_person(role_user: Callable[[str], User]) -> None:
    proposer = role_user("hr")
    reviewer = role_user("hr")
    sql = GOV_CHILDREN_COUNT.format(where="CHILD_NAME = 'Бат'")
    row = VerifiedQuery.objects.create(question="Хүүхдийн тоо", sql=sql, proposed_by=proposer)

    result = review.approve_rows(reviewer, [row.pk])

    assert result == {
        "done": 0,
        "skipped": 1,
        "refused": [f"#{row.pk} (SQL-д тодорхой ажилтны нэр эсвэл дугаар заасан байна)"],
    }


def test_approve_accepts_a_gender_literal(role_user: Callable[[str], User]) -> None:
    proposer = role_user("hr")
    reviewer = role_user("hr")
    row = VerifiedQuery.objects.create(
        question="Охин хүүхдийн тоо", sql=GOV_CHILDREN_COUNT.format(where="GENDER = 'F'"), proposed_by=proposer
    )

    assert review.approve_rows(reviewer, [row.pk]) == {"done": 1, "skipped": 0, "refused": []}


@pytest.mark.parametrize(
    "where",
    [
        "CHILD_NAME = 'Бат'",
        "CHILD_SURNAME IN ('Дорж', 'Бат')",
        "EMP_ID = 5",
        "5 = CHILD_ID",
        "CHILD_ID IN (1, 2)",
    ],
)
def test_names_a_person_refuses_name_and_id_literals(where: str) -> None:
    assert review.names_a_person(GOV_CHILDREN_COUNT.format(where=where))


@pytest.mark.parametrize(
    "where",
    [
        "GENDER = 'F'",
        "GENDER = 'M'",
        "CHILD_ID > 100",
        "CHILD_ID <= 1000000",
        "BIRTH_DATE >= '2010-01-01'",
        "CHILD_NAME = CHILD_SURNAME",
    ],
)
def test_names_a_person_accepts_gender_thresholds_and_columns(where: str) -> None:
    assert not review.names_a_person(GOV_CHILDREN_COUNT.format(where=where))
