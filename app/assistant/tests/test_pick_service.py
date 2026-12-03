"""Tests for the request-free pick and verify services (assistant.pick): the rules the pick and sql_verify views apply,
with no request in the way. The views' own HTTP answers are tested in test_views_table.py and test_verified.py."""

from collections.abc import Callable

import pytest
from accounts.models import User
from macs.models import Department

from assistant.models import HelpQuestion, Outcome, VerifiedQuery
from assistant.pick import PickError, PickInput, pick_answer, verify_answer
from assistant.tests.helpers import hire_one

GOOD_SQL = "SELECT COUNT(*) FROM GOV_CHILDREN"
REFUSED_SQL = "SELECT NO_SUCH_COLUMN FROM GOV_NOPE"


def _data(**overrides: str) -> PickInput:
    values = {
        "query": "",
        "param": "department",
        "id_text": "1",
        "rest": "[]",
        "want": "list",
        "chart_kind": "",
        "chart_by": "",
    }
    values.update(overrides)
    return PickInput(**values)


def _question(user: User, sql: str = GOOD_SQL, outcome: Outcome = Outcome.SQL) -> HelpQuestion:
    return HelpQuestion.objects.create(user=user, question="Хэдэн хүүхэдтэй вэ", outcome=outcome, sql=sql)


@pytest.mark.django_db
def test_pick_rejects_an_unknown_param(role_user: Callable[[str], User]) -> None:
    dept = Department.objects.create(name="Санхүү")
    with pytest.raises(PickError):
        pick_answer(role_user("hr"), _data(param="salary_from", id_text=str(dept.pk)))


@pytest.mark.django_db
def test_pick_rejects_a_non_numeric_id(role_user: Callable[[str], User]) -> None:
    with pytest.raises(PickError):
        pick_answer(role_user("hr"), _data(id_text="abc"))


@pytest.mark.django_db
def test_pick_rejects_a_bad_rest(role_user: Callable[[str], User]) -> None:
    dept = Department.objects.create(name="Санхүү")
    with pytest.raises(PickError):
        pick_answer(role_user("hr"), _data(id_text=str(dept.pk), rest="не json"))


@pytest.mark.django_db
def test_pick_rejects_a_missing_id_for_a_user_who_may_open_the_table(role_user: Callable[[str], User]) -> None:
    with pytest.raises(PickError):
        pick_answer(role_user("hr"), _data(id_text="999999"))


@pytest.mark.django_db
def test_pick_gives_the_same_denied_answer_for_any_id(role_user: Callable[[str], User]) -> None:
    dept = Department.objects.create(name="Санхүү")
    staff = role_user("staff")  # no report right: may not open the table
    real = pick_answer(staff, _data(id_text=str(dept.pk)))
    missing = pick_answer(staff, _data(id_text="999999"))
    assert real.outcome == Outcome.TABLE
    assert real.table is not None and real.table.status == "denied"
    assert missing.table is not None and missing.table.status == "denied"


@pytest.mark.django_db
def test_valid_pick_adds_the_id_and_keeps_known_want_and_chart(role_user: Callable[[str], User]) -> None:
    actor = role_user("hr")
    hire_one(actor)
    dept = Department.objects.get(name="Санхүү")
    result = pick_answer(actor, _data(id_text=str(dept.pk), want="count"))
    assert result.outcome == Outcome.TABLE
    assert result.entry is None and result.also is None and result.lead == ""
    assert result.table is not None
    assert result.table.query == f"department={dept.pk}"
    assert result.table.want == "count"
    assert result.table.count == 1


@pytest.mark.django_db
def test_valid_pick_drops_an_unknown_want_and_chart_kind(role_user: Callable[[str], User]) -> None:
    actor = role_user("hr")
    hire_one(actor)
    dept = Department.objects.get(name="Санхүү")
    result = pick_answer(actor, _data(id_text=str(dept.pk), want="bogus", chart_kind="bogus"))
    assert result.table is not None
    assert result.table.want == "list"
    assert result.table.chart_kind == ""


@pytest.mark.django_db
def test_valid_pick_keeps_a_known_chart_kind(role_user: Callable[[str], User]) -> None:
    actor = role_user("hr")
    hire_one(actor)
    dept = Department.objects.get(name="Санхүү")
    result = pick_answer(actor, _data(id_text=str(dept.pk), want="chart", chart_kind="pie"))
    assert result.table is not None
    assert result.table.want == "chart"
    assert result.table.chart_kind == "pie"


@pytest.mark.django_db
def test_verify_is_true_once_and_creates_one_row(role_user: Callable[[str], User]) -> None:
    user = role_user("hr")
    question = _question(user)
    assert verify_answer(user, str(question.pk)) is True
    assert VerifiedQuery.objects.filter(source=question).count() == 1
    assert verify_answer(user, str(question.pk)) is True
    assert VerifiedQuery.objects.filter(source=question).count() == 1


@pytest.mark.django_db
def test_verify_is_false_for_another_users_question(role_user: Callable[[str], User]) -> None:
    owner = role_user("hr")
    other = role_user("hr")
    question = _question(owner)
    assert verify_answer(other, str(question.pk)) is False
    assert not VerifiedQuery.objects.filter(source=question).exists()


@pytest.mark.django_db
def test_verify_is_false_for_a_non_sql_outcome(role_user: Callable[[str], User]) -> None:
    user = role_user("hr")
    question = _question(user, outcome=Outcome.NONE)
    assert verify_answer(user, str(question.pk)) is False
    assert not VerifiedQuery.objects.exists()


@pytest.mark.django_db
def test_verify_is_false_for_empty_sql(role_user: Callable[[str], User]) -> None:
    user = role_user("hr")
    question = _question(user, sql="")
    assert verify_answer(user, str(question.pk)) is False
    assert not VerifiedQuery.objects.exists()


@pytest.mark.django_db
def test_verify_is_false_for_a_non_decimal_id(role_user: Callable[[str], User]) -> None:
    user = role_user("hr")
    _question(user)
    assert verify_answer(user, "1.5") is False
    assert verify_answer(user, "abc") is False
    assert not VerifiedQuery.objects.exists()


@pytest.mark.django_db
def test_verify_is_false_for_sql_the_checker_refuses(role_user: Callable[[str], User]) -> None:
    user = role_user("hr")
    question = _question(user, sql=REFUSED_SQL)
    assert verify_answer(user, str(question.pk)) is False
    assert not VerifiedQuery.objects.filter(source=question).exists()
