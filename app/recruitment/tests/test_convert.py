"""Convert to employee: the redirect and its prefill, who may use it, and the button (Review Focus 2, 3)."""

from datetime import date

import pytest
from accounts.models import User
from django.contrib.auth.models import Group

from recruitment.models import Candidate, Stage, Vacancy
from recruitment.services import convert, pipeline

from .conftest import make_manager, make_vacancy


@pytest.fixture
def hr(hr_user: User) -> User:
    hr_user.groups.add(Group.objects.get(name="HR"))  # the hire form needs the employee right too
    return hr_user


def test_start_suggestion_is_today_unless_desired_start_is_future(candidate: Candidate, vacancy: Vacancy) -> None:
    today = date(2026, 11, 2)
    vacancy.deadline = date(2026, 12, 15)  # the deadline is never used for the start date
    assert convert.prefill_params(candidate, today)["start"] == "2026-11-02"  # no desired start
    vacancy.desired_start = date(2026, 10, 1)
    assert convert.prefill_params(candidate, today)["start"] == "2026-11-02"  # in the past
    vacancy.desired_start = today
    assert convert.prefill_params(candidate, today)["start"] == "2026-11-02"  # today is not "in the future"
    vacancy.desired_start = date(2026, 12, 1)
    assert convert.prefill_params(candidate, today)["start"] == "2026-12-01"


def test_convertible_rules(hr: User, candidate: Candidate, actor: User) -> None:
    assert convert.convertible(hr, str(candidate.pk)) == candidate
    for bad in ("", "abc", "0", "-1", "99999999", None, "1e3"):
        assert convert.convertible(hr, bad) is None
    other = User.objects.create_user("nobody", password="x-long-pass-123")  # noqa: S106
    assert convert.convertible(other, str(candidate.pk)) is None  # cannot see it, cannot manage
    pipeline.move(candidate, Stage.OFFER, by=actor)
    assert convert.convertible(hr, str(candidate.pk)) is not None  # any non-closed stage


def test_hiring_manager_is_not_a_converter(actor: User) -> None:
    manager_user, manager_emp = make_manager(actor, "mgr_d", "УБ10000004")
    cand = pipeline.add_candidate(make_vacancy("В", manager=manager_emp), by=actor, surname="А", given_name="Б")
    assert convert.convertible(manager_user, str(cand.pk)) is None


