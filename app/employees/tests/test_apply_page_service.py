"""The public form's rules with no request: the page, the final submit, the draft (services/apply_page.py)."""

import json
from typing import Any

import pytest
from accounts.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from macs.models import EducationLevel, FamilyRelation, ProfessionType

from employees.models import CompanySettings, Employee, SelfFormInvitation, SelfFormStatus
from employees.selfform.answers import (
    MAX_BODY_BYTES,
    MSG_PHOTO_NOT_IMAGE,
    PERSON_FIELDS,
    REQUIRED_PERSON,
    AnswerErrors,
)
from employees.selfform.notice import notice_digest, notice_for
from employees.selfform.service import create_invitation, revoke
from employees.services import apply_page
from employees.services.apply_page import FIELDS_TO_CHECK, ROW_PLACEHOLDER

from .conftest import named

pytestmark = pytest.mark.django_db

REGISTER = "УБ99112233"
TICKS_TEXT = "Хоёр зөвшөөрлийн нүдийг тэмдэглэнэ үү."


@pytest.fixture
def invitation(actor: User) -> SelfFormInvitation:
    return create_invitation(label="Сараа", branch=None, hours=None, by=actor)


def _person() -> dict[str, str]:
    return {
        "family_name": "Батын",
        "given_name": "Сараа",
        "register_no": REGISTER,
        "birth_date": "1999-11-22",
        "gender": "F",
        "work_phone": "99112233",
        "clan_name": "",
        "email": "",
    }


def _answers() -> dict[str, Any]:
    """A complete, valid final answer as the view builds it from the posted form (string values, pks as text)."""
    level = named(EducationLevel, "Бакалавр")
    profession = named(ProfessionType, "Нягтлан")
    relation = named(FamilyRelation, "Хүү")
    return {
        "person": _person(),
        "education": [
            {
                "org_name": "Монгол улсын их сургууль",
                "start_year": "2010",
                "end_year": "2014",
                "edu_level": str(level.pk),
                "profession_type": str(profession.pk),
            }
        ],
        "family": [
            {
                "relation": str(relation.pk),
                "given_name": "Бат",
                "surname": "",
                "birth_date": "1970-01-01",
                "job": "",
                "phone": "",
            }
        ],
        "contact": {"contact_type": "", "name": "", "relative": "", "value": ""},
    }


def _submit(inv: SelfFormInvitation, answers: dict[str, Any] | None = None, **changes: Any) -> apply_page.SubmitOutcome:
    values: dict[str, Any] = {
        "photo": None,
        "agreed": True,
        "consent": True,
        "notice_digest": None,
        "body_size": 100,
    } | changes
    return apply_page.submit(inv, answers if answers is not None else _answers(), **values)


def _stored(inv: SelfFormInvitation) -> SelfFormInvitation:
    return SelfFormInvitation.objects.get(pk=inv.pk)


def test_build_page_lists_person_fields_in_order_with_required_flags(invitation: SelfFormInvitation) -> None:
    page = apply_page.build_page(invitation, {}, {}, agreed=False, consent=False)

    assert [field.name for field in page.person_fields] == [f"person-{name}" for name in PERSON_FIELDS]
    assert {field.name for field in page.person_fields if field.required} == {
        f"person-{name}" for name in REQUIRED_PERSON
    }


def test_build_page_one_blank_row_when_none_stored_and_templates_use_the_placeholder(
    invitation: SelfFormInvitation,
) -> None:
    page = apply_page.build_page(invitation, {}, {}, agreed=False, consent=False)

    assert len(page.education_rows) == 1
    assert page.education_rows[0].index == 0
    assert all(field.value == "" for row in page.education_rows for field in row.fields)
    assert len(page.family_rows) == 1
    assert page.education_template.index == ROW_PLACEHOLDER
    assert f"edu-{ROW_PLACEHOLDER}-org_name" in [field.name for field in page.education_template.fields]
    assert f"fam-{ROW_PLACEHOLDER}-given_name" in [field.name for field in page.family_template.fields]


def test_build_page_puts_stored_values_into_fields_and_rows(invitation: SelfFormInvitation) -> None:
    answers = _answers()

    page = apply_page.build_page(invitation, answers, {}, agreed=False, consent=False)

    values = {field.name: field.value for field in page.person_fields}
    assert values["person-given_name"] == "Сараа"
    assert values["person-register_no"] == REGISTER
    row_values = {field.name: field.value for field in page.education_rows[0].fields}
    assert row_values["edu-0-org_name"] == "Монгол улсын их сургууль"
    assert {field.name: field.value for field in page.family_rows[0].fields}["fam-0-given_name"] == "Бат"


def test_build_page_splits_errors_by_input_and_whole_and_adds_the_check_line(invitation: SelfFormInvitation) -> None:
    errors = {
        "person.register_no": ["Регистрийн дугаар буруу."],
        "education.0.org_name": ["Сургуулийн нэр хоосон."],
        "form": ["Ерөнхий алдаа."],
    }

    page = apply_page.build_page(invitation, {}, errors, agreed=False, consent=False)

    assert page.errors == [FIELDS_TO_CHECK, "Ерөнхий алдаа."]
    register = next(field for field in page.person_fields if field.name == "person-register_no")
    assert register.errors == ["Регистрийн дугаар буруу."]
    assert page.education_rows[0].fields[0].errors == ["Сургуулийн нэр хоосон."]


def test_build_page_carries_notice_digest_and_hr_note_and_has_photo(invitation: SelfFormInvitation) -> None:
    invitation.hr_note = "Регистрийн дугаараа шалгана уу"
    invitation.photo_b64 = "AAAA"

    page = apply_page.build_page(invitation, {}, {}, agreed=True, consent=False)

    assert page.notice_digest == notice_digest(notice_for(CompanySettings.get()))
    assert page.notice == notice_for(CompanySettings.get())
    assert page.hr_note == "Регистрийн дугаараа шалгана уу"
    assert page.has_photo is True
    assert page.agreed_correct is True
    assert page.consent is False


def test_submit_done_creates_nothing_in_the_employee_table(invitation: SelfFormInvitation) -> None:
    employees_before = Employee.objects.count()

    outcome = _submit(invitation)

    assert outcome.code == "done"
    assert Employee.objects.count() == employees_before
    stored = _stored(invitation)
    assert stored.status == SelfFormStatus.SUBMITTED
    assert len(json.loads(stored.answers)["education"]) == 1


def test_submit_missing_ticks_is_refused_with_the_django_lines(invitation: SelfFormInvitation) -> None:
    outcome = _submit(invitation, consent=False)

    assert outcome.code == "refused"
    assert outcome.errors == {"form": [TICKS_TEXT]}
    assert _stored(invitation).status == SelfFormStatus.OPEN


def test_submit_notice_changed_clears_ticks(invitation: SelfFormInvitation) -> None:
    outcome = _submit(invitation, notice_digest="0" * 64)

    assert outcome.code == "refused"
    assert outcome.agreed is False
    assert outcome.consent is False
    assert "form" in outcome.errors
    stored = _stored(invitation)
    assert stored.status == SelfFormStatus.OPEN
    assert stored.consented_at is None


def test_submit_after_success_is_done_not_closed(invitation: SelfFormInvitation) -> None:
    first = _submit(invitation)
    second = _submit(invitation, _answers() | {"person": _person() | {"given_name": "Дахин"}})

    assert first.code == "done"
    assert second.code == "done"
    assert "Дахин" not in _stored(invitation).answers


def test_submit_after_revoke_is_closed(actor: User, invitation: SelfFormInvitation) -> None:
    revoke(invitation, by=actor)

    outcome = _submit(invitation)

    assert outcome.code == "closed"
    assert _stored(invitation).status == SelfFormStatus.REVOKED


def test_submit_refusal_keeps_the_draft(invitation: SelfFormInvitation) -> None:
    outcome = _submit(invitation, agreed=False)

    assert outcome.code == "refused"
    stored = json.loads(_stored(invitation).answers)
    assert stored["person"]["given_name"] == "Сараа"
    assert stored["education"][0]["org_name"] == "Монгол улсын их сургууль"


def test_submit_body_over_cap_is_bad_size_and_stores_nothing(invitation: SelfFormInvitation) -> None:
    outcome = _submit(invitation, body_size=MAX_BODY_BYTES + 1)

    assert outcome.code == "bad_size"
    assert "body" in outcome.errors
    stored = _stored(invitation)
    assert stored.status == SelfFormStatus.OPEN
    assert json.loads(stored.answers) == {}


def test_submit_bad_photo_stores_nothing(invitation: SelfFormInvitation) -> None:
    photo = SimpleUploadedFile("a.jpg", b"hello", content_type="image/jpeg")

    outcome = _submit(invitation, photo=photo)

    assert outcome.code == "refused"
    assert outcome.errors == {"photo": [MSG_PHOTO_NOT_IMAGE]}
    stored = _stored(invitation)
    assert stored.status == SelfFormStatus.OPEN
    assert stored.photo_b64 == ""


def test_save_draft_checked_closed_and_errors(actor: User, invitation: SelfFormInvitation) -> None:
    saved = apply_page.save_draft_checked(invitation, {"person": {"given_name": "Сараа"}, "contact": {}})
    assert saved == "saved"
    assert json.loads(_stored(invitation).answers)["person"]["given_name"] == "Сараа"

    too_many = {"person": {}, "education": [], "family": [{"given_name": "Бат"}] * 21, "contact": {}}
    with pytest.raises(AnswerErrors) as refused:
        apply_page.save_draft_checked(invitation, too_many)
    assert "family" in refused.value.errors

    revoke(invitation, by=actor)
    assert apply_page.save_draft_checked(invitation, {"person": {}, "contact": {}}) == "closed"
