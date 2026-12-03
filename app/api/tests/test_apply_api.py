"""The public employee form's JSON API: GET /api/v1/apply/{token}, POST .../draft and POST .../submit.

No login and no CSRF token: the token in the link is the key. These tests pin the answers (the page shape, the
answers_path of each input, the draft and the submit outcomes), the 404/429 of unknown tokens and the headers. The rules
are employees.services.apply_page and employees.selfform.service; the Django page has its own tests."""

import io
import json
import secrets
from datetime import timedelta
from typing import Any

import pytest
from accounts.models import SystemLogEntry, User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone
from employees.models import SelfFormInvitation, SelfFormStatus
from employees.selfform.answers import (
    MAX_PHOTO_BYTES,
    MSG_BODY_TOO_LARGE,
    MSG_EDUCATION_CAP,
    MSG_PHOTO_NOT_IMAGE,
    MSG_PHOTO_TOO_LARGE,
)
from employees.selfform.service import create_invitation, revoke, save_draft, send_back
from employees.services.apply_page import FIELDS_TO_CHECK
from PIL import Image

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
REGISTER = "УБ99112233"
TICKS_TEXT = "Хоёр зөвшөөрлийн нүдийг тэмдэглэнэ үү."
NOTE = "Утасны дугаараа засна уу."


@pytest.fixture(autouse=True)
def _fresh_throttle() -> None:
    cache.clear()


@pytest.fixture
def actor() -> User:
    return User.objects.create_user("apply_api_actor", password=PASSWORD)


@pytest.fixture
def invitation(actor: User) -> SelfFormInvitation:
    return create_invitation(label="Сараа", branch=None, hours=None, by=actor)


def _url(token: str, tail: str = "") -> str:
    return f"/api/v1/apply/{token}{tail}"


def _person(**extra: Any) -> dict[str, Any]:
    base = {
        "family_name": "Батын",
        "given_name": "Сараа",
        "register_no": REGISTER,
        "birth_date": "1999-11-22",
        "gender": "F",
        "work_phone": "99112233",
    }
    return base | extra


def _answers(**person_extra: Any) -> dict[str, Any]:
    return {"person": _person(**person_extra), "education": [], "family": [], "contact": {}}


def _submit_data(answers: dict[str, Any] | None = None, **extra: Any) -> dict[str, Any]:
    """The multipart fields the React page posts: the answers as JSON text and both ticks."""
    data: dict[str, Any] = {
        "answers": json.dumps(answers if answers is not None else _answers()),
        "agreed_correct": "on",
        "consent": "on",
    }
    return data | extra


def _draft(client: Client, token: str, answers: dict[str, Any]) -> Any:
    return client.post(_url(token, "/draft"), data=json.dumps({"answers": answers}), content_type="application/json")


def _values(page: dict[str, Any]) -> dict[str, str]:
    return {f["answers_path"]: f["value"] for f in page["person_fields"] + page["contact_fields"]}


def _stored(inv: SelfFormInvitation) -> SelfFormInvitation:
    return SelfFormInvitation.objects.get(pk=inv.pk)


def test_get_open_link_has_the_form_and_no_login_is_needed(invitation: SelfFormInvitation) -> None:
    response = Client().get(_url(invitation.token))

    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "open"
    page = body["page"]
    fields = {f["name"]: f for f in page["person_fields"]}
    assert fields["person-register_no"]["answers_path"] == "person.register_no"
    assert len(page["education_rows"]) == 1
    assert page["education_template"]["index"] == "__i__"
    assert page["education_template"]["fields"][0]["answers_path"] == "education.__i__.org_name"


def test_get_unknown_garbled_slashed_and_newline_tokens_are_the_same_404() -> None:
    client = Client()
    for token in ("nope", "%0A", "a%20b", "%25" * 20):
        response = client.get(_url(token))
        assert response.status_code == 404
        assert response.json()["code"] == "not_found"

    plain = client.get(_url("nope"))
    for path in ("/api/v1/apply/a/b", "/api/v1/apply/a%2Fb", "/api/v1/apply/a/b/c"):
        slashed = client.get(path)
        assert slashed.status_code == 404
        assert slashed.json() == plain.json()
        assert slashed.json()["code"] == "not_found"


def test_unknown_api_path_counts_against_the_throttle() -> None:
    client = Client()
    for index in range(20):
        assert client.get(f"/api/v1/apply/x{index}/extra").status_code == 404

    response = client.post("/api/v1/apply/x/extra/more")

    assert response.status_code == 429
    assert response.json()["code"] == "too_many"


def test_get_21st_unknown_token_is_429() -> None:
    client = Client()
    for _ in range(20):
        assert client.get(_url(secrets.token_urlsafe(24))).status_code == 404

    response = client.get(_url(secrets.token_urlsafe(24)))

    assert response.status_code == 429
    assert response.json()["code"] == "too_many"


@pytest.mark.parametrize("kind", ["submitted", "revoked", "expired", "confirmed", "purged"])
def test_get_closed_for_submitted_revoked_expired_confirmed_purged(
    kind: str, actor: User, invitation: SelfFormInvitation
) -> None:
    if kind == "revoked":
        revoke(invitation, by=actor)
    elif kind == "expired":
        SelfFormInvitation.objects.filter(pk=invitation.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    elif kind == "confirmed":
        SelfFormInvitation.objects.filter(pk=invitation.pk).update(status=SelfFormStatus.CONFIRMED)
    elif kind == "purged":
        SelfFormInvitation.objects.filter(pk=invitation.pk).update(purged_at=timezone.now())
    else:
        SelfFormInvitation.objects.filter(pk=invitation.pk).update(status=SelfFormStatus.SUBMITTED)

    response = Client().get(_url(invitation.token))

    assert response.status_code == 200
    assert response.json() == {"state": "closed", "page": None}


def test_get_never_contains_other_employee_data(actor: User, invitation: SelfFormInvitation) -> None:
    other = create_invitation(label="Бусад", branch=None, hours=None, by=actor)
    save_draft(other, {"person": {"family_name": "Чулуун"}, "education": [], "family": [], "contact": {}})

    response = Client().get(_url(invitation.token))

    assert response.status_code == 200
    assert "Чулуун" not in response.text


def test_get_send_back_shows_stored_answers_and_hr_note(actor: User, invitation: SelfFormInvitation) -> None:
    save_draft(invitation, _answers(given_name="Анхны"))
    SelfFormInvitation.objects.filter(pk=invitation.pk).update(status=SelfFormStatus.SUBMITTED)
    send_back(_stored(invitation), note=NOTE, by=actor)

    page = Client().get(_url(invitation.token)).json()["page"]

    assert page["hr_note"] == NOTE
    assert _values(page)["person.given_name"] == "Анхны"


def test_draft_saves_and_get_shows_it(invitation: SelfFormInvitation) -> None:
    client = Client()

    response = _draft(client, invitation.token, _answers(given_name="Сараа Дахин"))

    assert response.status_code == 204
    page = client.get(_url(invitation.token)).json()["page"]
    assert _values(page)["person.given_name"] == "Сараа Дахин"


def test_draft_needs_no_csrf_token(invitation: SelfFormInvitation) -> None:
    response = _draft(Client(enforce_csrf_checks=True), invitation.token, _answers())

    assert response.status_code == 204


def test_draft_oversize_is_413_and_too_many_rows_is_400(invitation: SelfFormInvitation) -> None:
    client = Client()
    oversize = {"answers": {"person": {"family_name": "x" * 200_001}}}

    too_big = client.post(_url(invitation.token, "/draft"), data=json.dumps(oversize), content_type="application/json")

    assert too_big.status_code == 413
    assert too_big.json()["code"] == "too_large"

    too_many = _draft(client, invitation.token, {"education": [{"org_name": "A"}] * 11})
    assert too_many.status_code == 400
    assert too_many.json()["errors"]["education"] == [MSG_EDUCATION_CAP]


def test_deeply_nested_json_is_400_not_500(invitation: SelfFormInvitation) -> None:
    client = Client()
    nested = b'{"answers": ' + b"[" * 50_000 + b"]" * 50_000 + b"}"  # under the 200 000-byte cap

    draft = client.post(_url(invitation.token, "/draft"), data=nested, content_type="application/json")

    assert draft.status_code == 400
    submit = client.post(_url(invitation.token, "/submit"), {"answers": "[" * 100_000})
    assert submit.status_code == 400
    assert _stored(invitation).status == SelfFormStatus.OPEN


def test_draft_on_closed_is_409(actor: User, invitation: SelfFormInvitation) -> None:
    revoke(invitation, by=actor)

    response = _draft(Client(), invitation.token, _answers())

    assert response.status_code == 409
    assert response.json() == {"code": "closed"}


def test_submit_done(invitation: SelfFormInvitation) -> None:
    response = Client().post(_url(invitation.token, "/submit"), _submit_data())

    assert response.status_code == 200
    assert response.json() == {"state": "done"}
    assert _stored(invitation).status == SelfFormStatus.SUBMITTED


def test_submit_missing_ticks_is_ok_false_with_whole_lines(invitation: SelfFormInvitation) -> None:
    data = {"answers": json.dumps(_answers())}

    response = Client().post(_url(invitation.token, "/submit"), data)

    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "open"
    assert body["ok"] is False
    assert TICKS_TEXT in body["whole"]
    assert body["page"]["agreed_correct"] is False


def test_submit_field_errors_come_back_by_path(invitation: SelfFormInvitation) -> None:
    answers = _answers()
    del answers["person"]["family_name"]

    response = Client().post(_url(invitation.token, "/submit"), _submit_data(answers))

    body = response.json()
    assert body["ok"] is False
    assert "person.family_name" in body["errors"]
    fields = {f["name"]: f for f in body["page"]["person_fields"]}
    assert fields["person-family_name"]["errors"]


def test_submit_twice_second_is_done_and_audited_once(invitation: SelfFormInvitation) -> None:
    client = Client()
    assert client.post(_url(invitation.token, "/submit"), _submit_data()).json() == {"state": "done"}

    second = client.post(_url(invitation.token, "/submit"), _submit_data(_answers(given_name="Дахин")))

    assert second.json() == {"state": "done"}
    assert SystemLogEntry.objects.filter(action="selfform_submitted").count() == 1
    assert "Дахин" not in _stored(invitation).answers


def test_submit_after_revoke_is_closed(actor: User, invitation: SelfFormInvitation) -> None:
    revoke(invitation, by=actor)

    response = Client().post(_url(invitation.token, "/submit"), _submit_data())

    assert response.json() == {"state": "closed"}


def test_submit_notice_changed_is_ok_false_and_clears_ticks(invitation: SelfFormInvitation) -> None:
    response = Client().post(_url(invitation.token, "/submit"), _submit_data(notice_digest="0" * 16))

    body = response.json()
    assert body["ok"] is False
    assert body["page"]["agreed_correct"] is False
    assert body["page"]["consent"] is False
    assert _stored(invitation).status == SelfFormStatus.OPEN


def test_submit_photo_not_image_and_oversize_each_give_their_line_and_store_nothing(
    invitation: SelfFormInvitation,
) -> None:
    client = Client()
    not_image = SimpleUploadedFile("photo.txt", b"hello world", content_type="text/plain")
    oversize = SimpleUploadedFile("big.png", b"0" * (MAX_PHOTO_BYTES + 1), content_type="image/png")

    for photo, message in ((not_image, MSG_PHOTO_NOT_IMAGE), (oversize, MSG_PHOTO_TOO_LARGE)):
        body = client.post(_url(invitation.token, "/submit"), _submit_data(photo=photo)).json()
        assert body["ok"] is False
        assert message in body["whole"]

    stored = _stored(invitation)
    assert stored.status == SelfFormStatus.OPEN
    assert stored.photo_b64 == ""


def test_submit_with_photo_stores_it_and_get_says_has_photo(actor: User, invitation: SelfFormInvitation) -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), "white").save(buffer, format="PNG")
    photo = SimpleUploadedFile("face.png", buffer.getvalue(), content_type="image/png")
    client = Client()

    response = client.post(_url(invitation.token, "/submit"), _submit_data(photo=photo))

    assert response.json() == {"state": "done"}
    assert _stored(invitation).photo_b64 != ""
    send_back(_stored(invitation), note=NOTE, by=actor)
    assert client.get(_url(invitation.token)).json()["page"]["has_photo"] is True


def test_every_answer_carries_no_store_and_same_origin_referrer(invitation: SelfFormInvitation) -> None:
    client = Client()
    responses = [
        client.get(_url(invitation.token)),
        _draft(client, invitation.token, {}),
        client.get(_url(secrets.token_urlsafe(24))),
        client.post(_url(invitation.token, "/submit"), _submit_data()),
    ]

    for response in responses:
        assert response["Cache-Control"] == "no-store"
        assert response["Referrer-Policy"] == "same-origin"


def test_hostile_hr_note_and_answers_come_back_as_plain_strings(invitation: SelfFormInvitation) -> None:
    hostile_note = '<script>alert("x")</script>'
    hostile_name = "<img src=x>"  # short enough for the name box, so it is kept whole
    SelfFormInvitation.objects.filter(pk=invitation.pk).update(hr_note=hostile_note)
    client = Client()
    _draft(client, invitation.token, _answers(given_name=hostile_name))

    response = client.get(_url(invitation.token))

    assert response["Content-Type"].startswith("application/json")
    page = response.json()["page"]
    assert page["hr_note"] == hostile_note
    assert _values(page)["person.given_name"] == hostile_name


def test_more_than_1000_fields_is_413_json_and_nothing_stored(invitation: SelfFormInvitation) -> None:
    data: dict[str, Any] = {f"extra{index}": "x" for index in range(1001)}
    data |= _submit_data()

    response = Client().post(_url(invitation.token, "/submit"), data)

    assert response.status_code == 413
    assert response.json() == {"code": "too_large", "detail": MSG_BODY_TOO_LARGE}
    assert response["Cache-Control"] == "no-store"
    assert response["Referrer-Policy"] == "same-origin"
    stored = _stored(invitation)
    assert stored.status == SelfFormStatus.OPEN
    assert stored.answers in ("", "{}")  # nothing typed was stored


def test_submit_over_the_django_body_limit_is_413_json(invitation: SelfFormInvitation) -> None:
    data = _submit_data()
    data["answers"] = "x" * 2_600_000  # over Django's 2.5 MB body limit: refused before the view

    response = Client().post(_url(invitation.token, "/submit"), data)

    assert response.status_code == 413
    assert response.json() == {"code": "too_large", "detail": MSG_BODY_TOO_LARGE}
    assert _stored(invitation).status == SelfFormStatus.OPEN


def test_field_error_puts_the_check_fields_line_first_in_whole(invitation: SelfFormInvitation) -> None:
    answers = _answers()
    del answers["person"]["family_name"]

    body = Client().post(_url(invitation.token, "/submit"), _submit_data(answers)).json()

    assert body["whole"][0] == FIELDS_TO_CHECK
    assert body["page"]["errors"] == body["whole"]


def test_whole_only_error_does_not_add_the_check_fields_line(invitation: SelfFormInvitation) -> None:
    body = Client().post(_url(invitation.token, "/submit"), {"answers": json.dumps(_answers())}).json()

    assert body["ok"] is False
    assert body["errors"] == {}
    assert FIELDS_TO_CHECK not in body["whole"]
    assert body["whole"] == body["page"]["errors"]
