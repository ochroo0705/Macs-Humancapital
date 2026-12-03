"""The help assistant's API under /api/v1/assistant: the ask, pick and verify routes, their refusals and their
no-store header. The cards come from assistant.answer_card and the services; these tests pin the API's shape and rules
with a fake provider in place of the model (the same fake as the Django view tests)."""

import itertools
import json
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import Any

import pytest
from accounts.models import User
from assistant.entries import ENTRY_BY_KEY, HelpEntry
from assistant.models import HelpQuestion, Outcome, VerifiedQuery
from assistant.plan import Part, Plan
from assistant.providers import Choice
from assistant.role_users import make_role_user as build_role_user
from assistant.services import ASK_PER_HOUR
from assistant.tests.helpers import fake_plan, hire_one
from assistant.words import FilterWords
from django.test import Client
from employees.tests.conftest import _no_offboarding_templates  # noqa: F401 (autouse)
from macs.models import Department

ASK = "/api/v1/assistant/ask"
PICK = "/api/v1/assistant/pick"
VERIFY = "/api/v1/assistant/verify"
LIMITED = "Нэг цагт 20-оос олон асуулт асуух боломжгүй. Түр хүлээгээд дахин оролдоно уу."
ASSISTANT_OFF = {
    "field_errors": {},
    "form_errors": ["Энэ боломж одоогоор идэвхгүй байна. Байгууллагын тохиргооноос асаана."],
    "code": "assistant_off",
}
GOOD_SQL = "SELECT COUNT(*) FROM GOV_CHILDREN"
PASSWORD = "x-long-pass-123"  # noqa: S105
_NAMES = itertools.count(1)
pytestmark = pytest.mark.django_db


class FakeProvider:
    """A provider whose plan() is a canned Plan and whose choose() is a canned Choice; it records the `previous` query
    each plan call received."""

    name = "fake"
    model = "fake-model"

    def __init__(self, choice: Choice | None = None, plan: Plan | None = None) -> None:
        self.choice = choice or Choice(entry="", also="", lead="")
        self.table = plan  # read by fake_plan: a Plan here is the plan; otherwise the choice is the plan
        self.previous: list[str] = []

    def choose(self, question: str, entries: Sequence[HelpEntry], refusals: Sequence[str] = ()) -> Choice:
        return self.choice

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
    ) -> Plan:
        self.previous.append(previous)
        return fake_plan(self, question, entries, refusals)


def _table_plan(parts: Sequence[Part] = (), want: str = "list") -> Plan:
    return Plan(
        tool="staff_table",
        entry="",
        also="",
        lead="",
        parts=tuple(parts),
        unmapped=(),
        want=want,
        chart_kind="",
        chart_by="",
    )


@pytest.fixture
def role_user(db: None) -> Callable[[str], User]:
    actor = User.objects.create_superuser("api_assistant_actor", password=PASSWORD)

    def make(kind: str) -> User:
        return build_role_user(actor, kind, f"api_assistant_{kind}_{next(_NAMES)}")

    return make


def _post(client: Client, path: str, body: dict[str, object]) -> Any:
    return client.post(path, json.dumps(body, ensure_ascii=False), content_type="application/json")


def _enable(monkeypatch: pytest.MonkeyPatch, provider: object) -> None:
    monkeypatch.setattr("api.assistant.get_provider", lambda: provider)


def _no_provider_call() -> None:
    raise AssertionError("the pick route must not ask the model")


def test_ask_anonymous_is_401(client: Client) -> None:
    response = _post(client, ASK, {"q": "яаж"})
    assert response.status_code == 401


def test_ask_blank_question_is_400_with_form_errors(client: Client, role_user: Callable[[str], User]) -> None:
    client.force_login(role_user("hr"))
    response = _post(client, ASK, {"q": "   "})
    assert response.status_code == 400
    assert response.json()["form_errors"]
    assert response["Cache-Control"] == "no-store"


def test_ask_is_404_assistant_off_when_no_provider(
    client: Client, role_user: Callable[[str], User], monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable(monkeypatch, None)
    client.force_login(role_user("hr"))
    response = _post(client, ASK, {"q": "яаж чөлөө бүртгэх вэ"})
    assert response.status_code == 404
    assert response.json() == ASSISTANT_OFF
    assert response["Cache-Control"] == "no-store"


def test_ask_entry_card_has_a_modal_link(
    client: Client, role_user: Callable[[str], User], monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable(monkeypatch, FakeProvider(choice=Choice(entry="leave.record", also="", lead="Чөлөө бүртгэх хэсэг.")))
    client.force_login(role_user("hr"))
    response = _post(client, ASK, {"q": "ажилтанд чөлөө яаж оруулах вэ"})
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    card = response.json()
    assert card["kind"] == "entry"
    assert card["question_id"] > 0
    assert card["lead"] == "Чөлөө бүртгэх хэсэг."
    assert card["lines"] == list(ENTRY_BY_KEY["leave.record"].steps)
    modal = [link for link in card["links"] if link["open"] and link["open"]["popup"]]
    assert modal
    assert modal[0]["open"]["kind"] == "popup"
    assert modal[0]["open"]["popup"] == "leave_add"


def test_ask_table_card_then_pick_gives_a_list_card(
    client: Client, role_user: Callable[[str], User], monkeypatch: pytest.MonkeyPatch
) -> None:
    actor = role_user("hr")
    for name in ("Санхүүгийн төлөвлөлт", "Санхүүгийн тайлан"):
        Department.objects.create(name=name)
    hire_one(actor, department="Санхүүгийн хяналт")  # also creates that department, with one person in it
    _enable(monkeypatch, FakeProvider(plan=_table_plan([Part("department", "санхүү")])))
    client.force_login(role_user("hr"))
    card = _post(client, ASK, {"q": "санхүүгийн хүмүүс"}).json()
    assert card["kind"] == "table"
    assert len(card["choices"]) == 3
    body = card["choices"][0]["pick"]
    assert set(body) == {"query", "param", "id", "rest", "want", "chart_kind", "chart_by"}
    assert isinstance(body["id"], int)

    dept = Department.objects.get(name="Санхүүгийн хяналт")
    picked = _post(
        client,
        PICK,
        {"query": "", "param": "department", "id": str(dept.pk), "rest": [], "want": "count"},
    )
    assert picked.status_code == 200
    assert picked["Cache-Control"] == "no-store"
    assert picked.json()["kind"] == "table"
    assert picked.json()["headline"] == "1 хүн байна."


def test_ask_limited_after_twenty_questions(
    client: Client, role_user: Callable[[str], User], monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable(monkeypatch, FakeProvider(choice=Choice(entry="leave.record", also="", lead="Чөлөө.")))
    user = role_user("hr")
    for _ in range(ASK_PER_HOUR):
        HelpQuestion.objects.create(user=user, question="чөлөө", outcome=Outcome.ANSWERED)
    client.force_login(user)
    card = _post(client, ASK, {"q": "чөлөө яаж авах вэ"}).json()
    assert card["kind"] == "message"
    assert card["headline"] == LIMITED


def test_ask_ignores_an_oversized_prev(
    client: Client, role_user: Callable[[str], User], monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = FakeProvider(plan=_table_plan())
    _enable(monkeypatch, provider)
    client.force_login(role_user("hr"))
    _post(client, ASK, {"q": "санхүүд хэн байна вэ", "prev": "department=" + "1" * 5000})
    assert provider.previous
    assert all(previous == "" for previous in provider.previous)


@pytest.mark.parametrize(
    "body",
    [
        {"query": "", "param": "nope", "id": "1"},  # a param outside LOOKUPS
    ],
    ids=["unknown-param"],
)
def test_pick_is_400_for_bad_input(
    client: Client, role_user: Callable[[str], User], monkeypatch: pytest.MonkeyPatch, body: dict[str, object]
) -> None:
    monkeypatch.setattr("api.assistant.get_provider", _no_provider_call)  # a pick never asks the model
    client.force_login(role_user("hr"))
    response = _post(client, PICK, body)
    assert response.status_code == 400
    assert response["Cache-Control"] == "no-store"


def test_pick_refuses_a_bool_id_before_the_service(
    client: Client, role_user: Callable[[str], User], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Refused by the request schema (StrictInt), so this 400 comes from the validation handler: no no-store header.
    monkeypatch.setattr("api.assistant.get_provider", _no_provider_call)
    client.force_login(role_user("hr"))
    response = _post(client, PICK, {"query": "", "param": "department", "id": True})
    assert response.status_code == 400


def test_pick_is_400_for_too_many_rest_pairs_on_a_real_row(
    client: Client, role_user: Callable[[str], User], monkeypatch: pytest.MonkeyPatch
) -> None:
    dept = Department.objects.create(name="Санхүү")  # a real row, so only the rest rule can fail
    monkeypatch.setattr("api.assistant.get_provider", _no_provider_call)
    client.force_login(role_user("hr"))
    body = {"query": "", "param": "department", "id": dept.pk, "rest": [["department", "x"]] * 13}
    response = _post(client, PICK, body)
    assert response.status_code == 400
    assert response["Cache-Control"] == "no-store"


def test_pick_accepts_the_card_body_verbatim(
    client: Client, role_user: Callable[[str], User], monkeypatch: pytest.MonkeyPatch
) -> None:
    actor = role_user("hr")
    for name in ("Санхүүгийн төлөвлөлт", "Санхүүгийн тайлан"):
        Department.objects.create(name=name)
    hire_one(actor, department="Санхүүгийн хяналт")
    _enable(monkeypatch, FakeProvider(plan=_table_plan([Part("department", "санхүү")])))
    client.force_login(role_user("hr"))
    card = _post(client, ASK, {"q": "санхүүгийн хүмүүс"}).json()
    body = card["choices"][0]["pick"]  # posted exactly as the card sends it back: id is an int

    monkeypatch.setattr("api.assistant.get_provider", _no_provider_call)
    response = _post(client, PICK, body)

    assert response.status_code == 200
    picked = response.json()
    assert picked["kind"] == "table"
    assert picked["choices"] == []
    assert picked["ask_note"] == ""


def test_pick_gives_the_denied_card_for_a_user_without_the_table_right(
    client: Client, role_user: Callable[[str], User]
) -> None:
    client.force_login(role_user("none"))
    response = _post(client, PICK, {"query": "", "param": "department", "id": "999999"})
    assert response.status_code == 200
    card = response.json()
    assert card["kind"] == "table"
    assert card["not_applied"]


def test_verify_is_false_for_another_users_question(client: Client, role_user: Callable[[str], User]) -> None:
    owner = role_user("hr")
    question = HelpQuestion.objects.create(user=owner, question="Хэдэн?", outcome=Outcome.SQL, sql=GOOD_SQL)
    client.force_login(role_user("hr"))
    response = _post(client, VERIFY, {"question_id": str(question.pk)})
    assert response.status_code == 200
    assert response.json() == {"ok": False}
    assert response["Cache-Control"] == "no-store"


def test_verify_is_true_for_the_askers_sql_answer(client: Client, role_user: Callable[[str], User]) -> None:
    asker = role_user("hr")
    question = HelpQuestion.objects.create(user=asker, question="Хэдэн?", outcome=Outcome.SQL, sql=GOOD_SQL)
    client.force_login(asker)
    response = _post(client, VERIFY, {"question_id": str(question.pk)})
    assert response.json() == {"ok": True}
    assert VerifiedQuery.objects.filter(source=question).exists()


def test_every_answer_is_no_store_for_a_signed_in_user(
    client: Client, role_user: Callable[[str], User], monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable(monkeypatch, FakeProvider(choice=Choice(entry="", also="", lead="")))
    client.force_login(role_user("hr"))
    for path, body in ((ASK, {"q": "пицца"}), (ASK, {"q": " "}), (VERIFY, {"question_id": "x"})):
        assert _post(client, path, body)["Cache-Control"] == "no-store"
