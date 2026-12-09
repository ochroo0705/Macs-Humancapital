"""Tests for the central AI proxy's limit: the answer carries the reset time, the card shows it in Ulaanbaatar time, and
an ordinary provider error still shows the generic line. The governed-SQL path is tested end to end with the database
seams patched, and at the lowest layer (sql_answer) without a database."""

from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any

import pytest
from accounts.models import User
from django.utils import timezone
from sqlcore.catalogue import Catalogue, Column, View

from assistant import services, sqlanswer
from assistant.answer_card import card_of
from assistant.entries import HelpEntry
from assistant.models import HelpQuestion, Outcome
from assistant.plan import Plan
from assistant.providers import LimitReachedError, ProviderError
from assistant.services import answer
from assistant.sqlanswer import sql_answer
from assistant.sqleval import SqlCase, check_sql_case
from assistant.words import FilterWords

DAY = date(2026, 12, 3)
QUESTION = "яаж чөлөө бүртгэх вэ"
RESET = datetime(2026, 12, 3, 16, 30, tzinfo=UTC)  # 00:30 the next day in Asia/Ulaanbaatar (UTC+8, no DST)
NOW = datetime(2026, 12, 4, 1, 0, tzinfo=UTC)  # 09:00 on 2026-12-04 in Asia/Ulaanbaatar: RESET is that same day
GENERIC = "Хариулт авч чадсангүй. Дахин оролдоно уу."
CHILDREN = View(
    name="GOV_CHILDREN",
    description="One row per child of an employee.",
    columns=(Column("EMP_ID", "Employee id"), Column("CHILD_NAME", "Child name")),
)
SQL_PLAN = Plan(
    tool="sql",
    entry="",
    also="",
    lead="",
    parts=(),
    unmapped=(),
    want="list",
    chart_kind="",
    chart_by="",
)


class PlanProvider:
    """A provider whose plan() either returns a plan or raises an error; complete_json raises the same error on the
    governed-SQL path when `sql_error` is given."""

    name = "fake"
    model = "fake-model"

    def __init__(
        self, plan_error: Exception | None = None, plan: Plan | None = None, sql_error: Exception | None = None
    ):
        self.plan_error = plan_error
        self.plan_result = plan
        self.sql_error = sql_error

    def choose(self, question: str, entries: Sequence[HelpEntry], refusals: Sequence[str] = ()) -> Any:
        raise AssertionError("choose is not used by these tests")

    def plan(
        self,
        question: str,
        entries: Sequence[HelpEntry],
        words: Sequence[FilterWords],
        phrases: Mapping[str, list[str]],
        today: date,
        previous: str = "",
        refusals: Sequence[str] = (),
        table_examples: Sequence[tuple[str, str]] = (),
        field_hints: Sequence[object] = (),
        **_extra: Any,
    ) -> Plan:
        if self.plan_error is not None:
            raise self.plan_error
        assert self.plan_result is not None
        return self.plan_result

    def complete_json(self, system: str, user: str, schema: Any = None) -> Any:
        if self.sql_error is not None:
            raise self.sql_error
        raise AssertionError("complete_json is not expected on this path")


class SqlHost:
    """A governed host with one view; nothing is run, because the provider fails first."""

    def __init__(self) -> None:
        self.catalogue = Catalogue(views=(CHILDREN,))

    def catalogue_for(self, user: object) -> Catalogue:
        return self.catalogue

    def execute(self, user: object, query: Any, limits: Any) -> Any:
        raise AssertionError("the query must not run")

    def cancel(self, user: object) -> None:
        pass


@pytest.fixture
def sql_switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The governed SQL setting is on and the database is ready; no examples or known values are read."""
    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: True)
    monkeypatch.setattr(sqlanswer, "_database_ready", lambda: True)
    monkeypatch.setattr(sqlanswer, "examples_for", lambda catalogue, text: ())
    monkeypatch.setattr(sqlanswer, "known_values", lambda host, user, catalogue: "")
    monkeypatch.setattr(sqlanswer, "asker_line", lambda user: "")


@pytest.mark.django_db
def test_answer_sets_limit_reset_at(role_user: Callable[[str], User], approval_on: None) -> None:
    user = role_user("hr")
    provider = PlanProvider(plan_error=LimitReachedError(RESET))

    result = answer(user, QUESTION, DAY, provider)  # type: ignore[arg-type]

    assert result.outcome == Outcome.ERROR
    assert result.limit_reset_at == RESET
    assert result.error == "limit_reached"


@pytest.mark.django_db
def test_answer_sql_path_limit_reached(
    role_user: Callable[[str], User], approval_on: None, sql_switched_on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = role_user("hr")
    monkeypatch.setattr(sqlanswer, "HrHost", SqlHost)
    provider = PlanProvider(plan=SQL_PLAN, sql_error=LimitReachedError(RESET))

    result = answer(user, QUESTION, DAY, provider)  # type: ignore[arg-type]

    assert result.outcome == Outcome.ERROR
    assert result.limit_reset_at == RESET
    assert result.error == "limit_reached"


def test_sql_answer_lets_limit_reached_through(sql_switched_on: None) -> None:
    provider = PlanProvider(sql_error=LimitReachedError(RESET))

    with pytest.raises(LimitReachedError):
        sql_answer(object(), QUESTION, DAY, provider, SqlHost())  # type: ignore[arg-type]


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """The clock reads NOW, so 'today' in Asia/Ulaanbaatar is 2026-12-04 (the card reads timezone.now())."""
    monkeypatch.setattr(timezone, "now", lambda: NOW)


def _limit_headline(reset_at: datetime) -> str:
    result = services.Answer(
        outcome=Outcome.ERROR,
        entry=None,
        also=None,
        lead="",
        error="limit_reached",
        limit_reset_at=reset_at,
        question_id=5,
    )
    return card_of(User(), result).headline


def test_card_shows_limit_message_with_local_time(clock: None) -> None:
    card = card_of(
        User(),
        services.Answer(
            outcome=Outcome.ERROR,
            entry=None,
            also=None,
            lead="",
            error="limit_reached",
            limit_reset_at=RESET,
            question_id=5,
        ),
    )

    assert card.kind == "message"
    assert card.headline == "Хиймэл оюуны хязгаар дүүрсэн байна. 00:30 цагт дахин ашиглах боломжтой."


def test_card_naive_reset_does_not_crash(clock: None) -> None:
    naive = datetime(2026, 12, 3, 16, 30)  # treated as UTC, so the same local time as RESET

    assert "00:30" in _limit_headline(naive)


def test_card_reset_on_later_local_day_shows_date(clock: None) -> None:
    reset = datetime(2026, 12, 5, 0, 30, tzinfo=UTC)  # 08:30 on 2026-12-05 local

    assert _limit_headline(reset) == (
        "Хиймэл оюуны хязгаар дүүрсэн байна. 2026-12-05 08:30 цагт дахин ашиглах боломжтой."
    )


def test_utc_time_on_next_local_day_counts_as_next_day(clock: None) -> None:
    # 18:00 UTC on 12-04 is 02:00 on 12-05 in Asia/Ulaanbaatar: the UTC date is today, the local date is not.
    reset = datetime(2026, 12, 4, 18, 0, tzinfo=UTC)

    assert _limit_headline(reset) == (
        "Хиймэл оюуны хязгаар дүүрсэн байна. 2026-12-05 02:00 цагт дахин ашиглах боломжтой."
    )


@pytest.mark.django_db
def test_plain_provider_error_still_shows_generic_message(role_user: Callable[[str], User], approval_on: None) -> None:
    user = role_user("hr")
    provider = PlanProvider(plan_error=ProviderError("x"))

    result = answer(user, QUESTION, DAY, provider)  # type: ignore[arg-type]
    card = card_of(user, result)

    assert result.limit_reset_at is None
    assert card.headline == GENERIC


@pytest.mark.django_db
def test_limit_reached_row_is_logged_with_error_limit_reached(
    role_user: Callable[[str], User], approval_on: None
) -> None:
    user = role_user("hr")
    provider = PlanProvider(plan_error=LimitReachedError(RESET))

    answer(user, QUESTION, DAY, provider)  # type: ignore[arg-type]

    row = HelpQuestion.objects.get(user=user)
    assert row.outcome == "error"
    assert row.error == "limit_reached"


def test_eval_check_sql_case_survives_limit(sql_switched_on: None) -> None:
    # The eval harness keeps running after a proxy limit: the case is recorded as a provider failure, never raised.
    case = SqlCase("Хэд вэ?", "hr", truth=lambda user: [(1,)], compare="scalar")

    result = check_sql_case(case, object(), PlanProvider(sql_error=LimitReachedError(RESET)), SqlHost())  # type: ignore[arg-type]

    assert result.passed is False
    assert "provider limit reached" in result.reason
