"""Tests for the answer card service's pure helpers: the cleaned address query, the parts still to settle
(`parse_rest`), and the pick buttons of a table ask (`choices_of`), which must round-trip through `parse_rest`."""

import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal

import pytest
from accounts.models import User
from employees.models import Employee
from employees.palette import PersonHit
from macs.models import Department
from sqlcore.explain import Explanation

from assistant.actions import FieldAnswer, LeaveFormAnswer, field_address, leave_address
from assistant.answer_card import (
    MAX_REST,
    MAX_VALUE,
    PickBody,
    card_of,
    chart_of,
    choices_of,
    clean_query,
    parse_rest,
)
from assistant.entries import ENTRY_BY_KEY, HelpEntry
from assistant.models import Outcome
from assistant.people import PEOPLE_SHOWN
from assistant.plan import Part
from assistant.resolver import Candidate
from assistant.services import Answer
from assistant.sqlanswer import SqlAnswer
from assistant.tables import Ask, TableAnswer, table_answer


def _part(param: str, value: str) -> Part:
    return Part(param=param, value=value)


def test_clean_query_drops_a_query_over_the_cap() -> None:
    assert clean_query("a=1&" + "x" * 5000) == ""


def test_clean_query_keeps_a_short_valid_query() -> None:
    assert clean_query("department=3&emptype=5") == "department=3&emptype=5"


def test_parse_rest_rejects_more_than_the_cap() -> None:
    assert MAX_REST == 12
    assert parse_rest(json.dumps([["department", "1"]] * 13)) is None


def test_parse_rest_rejects_a_non_list() -> None:
    assert parse_rest(json.dumps({"department": "1"})) is None


def test_parse_rest_rejects_a_value_over_the_cap() -> None:
    assert MAX_VALUE == 200
    assert parse_rest(json.dumps([["department", "x" * 201]])) is None


def test_parse_rest_rejects_deep_nesting() -> None:
    assert parse_rest("[" * 80 + "]" * 80) is None


def test_parse_rest_returns_parts_for_a_valid_list() -> None:
    parts = parse_rest(json.dumps([["department", "3"], ["emptype", "5"]]))
    assert parts is not None
    assert [(part.param, part.value) for part in parts] == [("department", "3"), ("emptype", "5")]
    assert all(isinstance(part, Part) for part in parts)


@pytest.mark.django_db
def test_choices_of_pick_rest_round_trips_through_parse_rest(role_user: Callable[[str], User]) -> None:
    user = role_user("hr")
    Department.objects.create(name="Санхүүгийн хяналт")
    Department.objects.create(name="Санхүүгийн төлөвлөлт")
    later = _part("emptype", "5")
    ta = table_answer(user, [_part("department", "санхүү"), later])

    choices = choices_of(ta)

    assert len(choices) == 2
    pick = choices[0].pick
    assert pick.param == "department"
    assert pick.rest == [("emptype", "5")]
    assert all(isinstance(pair, tuple) for pair in pick.rest)
    parts = parse_rest(json.dumps([list(pair) for pair in pick.rest]))
    assert parts is not None
    assert [(part.param, part.value) for part in parts] == [(later.param, later.value)]


# --- card_of: the answer card's plain data, one builder per kind ---

STAFF_PATH = "/reports/staff-list/"
_ANON = User()  # card_of reads the user only for a list answer's chart; these tests need no account


def _always(_user: User, _day: date) -> bool:
    return True


def _entry(*, person: bool = True, modal: bool = False, url_name: str = "employees:list", note: str = "") -> HelpEntry:
    return HelpEntry(
        key="test.entry",
        title="Ажилтны карт",
        steps=("Жагсаалтаас сонгоно.", "Нээнэ."),
        url_name=url_name,
        modal=modal,
        need=_always,
        labels=(),
        note=note,
        person_tab="work" if person else None,
    )


def _hit(pk: int = 7, family: str = "Болд", given: str = "Бат", left: bool = False) -> PersonHit:
    return PersonHit(
        employee=Employee(pk=pk, family_name=family, given_name=given),
        left=left,
        position="Нягтлан",
        department="Санхүү",
    )


def _answer(
    outcome: str,
    *,
    entry: HelpEntry | None = None,
    also: HelpEntry | None = None,
    lead: str = "",
    people: tuple[PersonHit, ...] = (),
    table: TableAnswer | None = None,
    tool: str = "",
    sql_status: str = "",
) -> Answer:
    return Answer(
        outcome=Outcome(outcome),
        entry=entry,
        also=also,
        lead=lead,
        people=people,
        table=table,
        tool=tool,
        sql_status=sql_status,
        question_id=5,
    )


def _table(
    status: str = "list",
    *,
    want: str = "list",
    count: int | None = 3,
    query: str = "department=1",
    not_applied: tuple[str, ...] = (),
    ask: Ask | None = None,
    chart_kind: str = "",
    chart_by: str = "",
    rest: tuple[Part, ...] = (),
) -> TableAnswer:
    return TableAnswer(
        status=status,
        want=want,
        query=query,
        url=f"{STAFF_PATH}?{query}",
        count=count,
        chips=("Хэлтэс: Санхүү",) if status == "list" else (),
        not_applied=not_applied,
        ask=ask,
        rest=rest,
        chart_kind=chart_kind,
        chart_by=chart_by,
    )


def _ask() -> Ask:
    return Ask(
        param="department",
        label="Хэлтэс",
        candidates=(Candidate(id=1, name="Санхүүгийн хяналт"), Candidate(id=2, name="Санхүүгийн төлөвлөлт")),
        more=True,
    )


def test_entry_with_one_named_person_has_a_primary_page_link() -> None:
    entry = _entry()
    card = card_of(_ANON, _answer("answered", entry=entry, people=(_hit(),)))

    assert card.kind == "entry"
    assert card.question_id == 5
    assert card.headline == "Ажилтны карт"
    assert card.lines == ["Жагсаалтаас сонгоно.", "Нээнэ."]
    assert [(p.name, p.job, p.initials, p.left, p.link) for p in card.people] == [
        ("Болд Бат", "Нягтлан · Санхүү", "ББ", False, None)
    ]
    assert len(card.links) == 1
    assert card.links[0].label == "Нээх: Болд Бат →"
    assert card.links[0].path == entry.person_url(7)
    assert card.links[0].open is not None
    assert card.links[0].open.kind == "page"
    assert card.links[0].open.popup is None


def test_entry_job_skips_an_empty_part() -> None:
    hit = PersonHit(
        employee=Employee(pk=7, family_name="Болд", given_name="Бат"), left=True, position="", department=""
    )
    card = card_of(_ANON, _answer("answered", entry=_entry(), people=(hit,)))

    assert card.people[0].job == ""
    assert card.people[0].left is True


def test_modal_entry_opens_its_pop_up() -> None:
    entry = ENTRY_BY_KEY["leave.record"]
    card = card_of(_ANON, _answer("answered", entry=entry))

    assert card.kind == "entry"
    assert card.headline == entry.title
    assert card.people == []
    assert [link.label for link in card.links] == ["Нээх →"]
    assert card.links[0].open is not None
    assert card.links[0].open.popup == "leave_add"


def test_page_entry_without_people_has_a_page_link_and_no_popup() -> None:
    entry = _entry(person=False)
    card = card_of(_ANON, _answer("answered", entry=entry))

    assert [(link.label, link.path) for link in card.links] == [("Нээх →", entry.url())]
    assert card.links[0].open is not None
    assert card.links[0].open.kind == "page"
    assert card.links[0].open.popup is None
    assert card.note == ""


def test_several_people_are_capped_and_flag_more() -> None:
    hits = tuple(_hit(pk=i + 1, family=f"Ажил{i}", given="Бат") for i in range(PEOPLE_SHOWN + 2))
    entry = _entry()
    card = card_of(_ANON, _answer("answered", entry=entry, people=hits))

    assert len(card.people) == PEOPLE_SHOWN
    assert card.people_more is True
    assert card.people[0].link is not None
    assert card.people[0].link.path == entry.person_url(1)
    assert card.people[0].link.label == "Ажил0 Бат"
    assert card.people_heading == "Аль ажилтан бэ?"
    assert "Аль ажилтан бэ?" not in card.lines
    assert card.hint == ""
    assert [link.label for link in card.links] == ["… бусад"]
    assert card.links[0].path == entry.url()


def test_several_people_within_the_cap_do_not_flag_more() -> None:
    card = card_of(_ANON, _answer("answered", entry=_entry(), people=(_hit(1), _hit(2))))

    assert len(card.people) == 2
    assert card.people_more is False
    assert card.links == []


def test_person_bound_entry_without_people_gives_the_hint_and_the_page_link() -> None:
    entry = _entry(note="Заавар.")
    card = card_of(_ANON, _answer("answered", entry=entry))

    assert card.people == []
    assert card.note == "Заавар."
    assert card.hint == "Ажилтныг жагсаалтаас олж нээнэ үү."
    assert "Ажилтныг жагсаалтаас олж нээнэ үү." not in card.lines
    assert card.people_heading == ""
    assert [(link.label, link.path) for link in card.links] == [("Нээх →", entry.url())]


def test_also_adds_the_other_link_last() -> None:
    other = ENTRY_BY_KEY["leave.record"]
    card = card_of(_ANON, _answer("answered", entry=_entry(person=False), also=other))

    assert [link.label for link in card.links] == ["Нээх →", f"Эсвэл: {other.title} →"]
    assert card.links[1].open is not None
    assert card.links[1].open.popup == "leave_add"


def test_lead_comes_before_the_steps() -> None:
    card = card_of(_ANON, _answer("answered", entry=_entry(person=False), lead="Энэ бол товч заавар."))

    assert card.lead == "Энэ бол товч заавар."
    assert card.lines == ["Жагсаалтаас сонгоно.", "Нээнэ."]


def test_hostile_text_comes_back_as_raw_text() -> None:
    hit = PersonHit(
        employee=Employee(pk=7, family_name="<b>x</b>", given_name="Бат"),
        left=False,
        position="<img onerror=x>",
        department="<b>y</b>",
    )
    card = card_of(_ANON, _answer("answered", entry=_entry(), people=(hit,)))

    assert card.people[0].name == "<b>x</b> Бат"
    assert card.people[0].job == "<img onerror=x> · <b>y</b>"
    assert card.links[0].label == "Нээх: <b>x</b> Бат →"


def test_hostile_chips_and_not_applied_come_back_as_raw_text() -> None:
    ta = TableAnswer(
        status="list",
        want="list",
        query="department=1",
        url=f"{STAFF_PATH}?department=1",
        count=1,
        chips=("<b>chip</b>",),
        not_applied=("<img onerror=x>",),
        ask=None,
        rest=(),
        chart_kind="",
        chart_by="",
    )
    card = card_of(_ANON, _answer("table", table=ta))

    assert card.chips == ["<b>chip</b>"]
    assert card.not_applied == ["<img onerror=x>"]


def test_table_count_zero_headline() -> None:
    card = card_of(_ANON, _answer("table", table=_table(count=0)))

    assert card.kind == "table"
    assert card.question_id == 5
    assert card.headline == "Хэн ч олдсонгүй. Шүүлтүүрээ багасгаад үзнэ үү."
    assert [link.label for link in card.links] == ["Хүснэгт нээх →"]


def test_table_want_count_headline() -> None:
    card = card_of(_ANON, _answer("table", table=_table(want="count", count=4)))

    assert card.question_id == 5
    assert card.headline == "4 хүн байна."
    assert card.links[0].label == "Хүснэгт нээх →"


def test_table_plain_list_headline_and_list_fields() -> None:
    card = card_of(_ANON, _answer("table", table=_table(count=3)))

    assert card.question_id == 5
    assert card.headline == "Ажилтны хүснэгт шүүлтүүртэй нээхэд бэлэн: 3 хүн."
    assert card.context == "department=1"
    assert card.chips == ["Хэлтэс: Санхүү"]
    assert card.note == ""
    assert card.choices == []
    assert card.links[0].path == f"{STAFF_PATH}?department=1"


def test_table_list_has_no_context_outside_list() -> None:
    card = card_of(_ANON, _answer("table", table=_table("ask", count=None, ask=_ask())))

    assert card.context is None


@pytest.mark.django_db
def test_table_chart_headline_and_chart_link(role_user: Callable[[str], User]) -> None:
    ta = _table(want="chart", count=2, chart_kind="bar", chart_by="department")
    user = role_user("hr")
    chart = chart_of(user, ta)
    assert chart is not None
    card = card_of(user, _answer("table", table=ta))

    assert card.question_id == 5
    assert card.headline == f"График нээхэд бэлэн: 2 хүн · {chart['label']} · {chart['kind']}."
    assert [(link.label, link.path) for link in card.links] == [
        ("График нээх →", chart["url"]),
        ("Хүснэгт нээх →", ta.url),
    ]


def test_table_ask_has_choices_headline_note_and_more_line() -> None:
    ta = _table("ask", count=None, ask=_ask(), rest=(Part(param="emptype", value="5"),))
    card = card_of(_ANON, _answer("table", table=ta))

    assert card.kind == "table"
    assert card.question_id == 5
    assert card.headline == "Аль Хэлтэс вэ?"
    assert [choice.name for choice in card.choices] == ["Санхүүгийн хяналт", "Санхүүгийн төлөвлөлт"]
    assert card.choices[0].pick == PickBody(
        query="department=1", param="department", id=1, rest=[("emptype", "5")], want="list", chart_kind="", chart_by=""
    )
    parts = parse_rest(json.dumps([list(pair) for pair in card.choices[0].pick.rest]))
    assert parts is not None
    assert [(part.param, part.value) for part in parts] == [("emptype", "5")]
    assert card.question_id == 5
    assert card.note == ""
    assert card.ask_note == "Сонгосны дараа хүснэгт нээгдэнэ."
    assert card.ask_more == "Өөр нэр бол асуултаа дэлгэрэнгүй бичнэ үү."
    assert card.lines == []
    assert card.links == []
    assert card.chips == []
    assert card.context is None


def test_table_ask_without_more_has_no_more_line() -> None:
    ask = Ask(param="department", label="Хэлтэс", candidates=(Candidate(id=1, name="Санхүү"),), more=False)
    card = card_of(_ANON, _answer("table", table=_table("ask", count=None, ask=ask)))

    assert card.lines == []
    assert card.note == ""
    assert card.ask_note == "Сонгосны дараа хүснэгт нээгдэнэ."
    assert card.ask_more == ""


def test_denied_table_shows_only_the_not_applied_lines() -> None:
    ta = _table("denied", count=None, query="", not_applied=("Хэлтэс олдсонгүй.",))
    card = card_of(_ANON, _answer("table", table=ta))

    assert card.kind == "table"
    assert card.question_id == 5
    assert card.headline == ""
    assert card.not_applied == ["Хэлтэс олдсонгүй."]
    assert card.links == []
    assert card.choices == []
    assert card.chips == []
    assert card.context is None


@pytest.mark.parametrize(
    ("answer", "headline"),
    [
        (
            _answer("none", tool="sql", sql_status="off"),
            "Энэ боломж одоогоор идэвхгүй байна. Байгууллагын тохиргооноос асаана.",
        ),
        (
            _answer("none", tool="sql", sql_status="unavailable"),
            "Энэ асуултад өгөгдлөөс хариулах боломжгүй байна.",
        ),
        (
            _answer("none", tool="sql", sql_status="refused"),
            "Энэ асуултад өгөгдлөөс найдвартай хариулж чадсангүй. Асуултаа тодруулаад үзнэ үү.",
        ),
        (
            _answer("none", tool="sql", sql_status="ok"),
            "Энэ асуултад хариулт олдсонгүй. Асуултаа өөрөөр бичээд үзнэ үү.",
        ),
        (
            _answer("none"),
            "Энэ асуултад хариулт олдсонгүй. Асуултаа өөрөөр бичээд үзнэ үү.",
        ),
        (_answer("error"), "Хариулт авч чадсангүй. Дахин оролдоно уу."),
        (
            _answer("limited"),
            "Нэг цагт 20-оос олон асуулт асуух боломжгүй. Түр хүлээгээд дахин оролдоно уу.",
        ),
    ],
)
def test_message_kinds_copy_the_template_line(answer: Answer, headline: str) -> None:
    card = card_of(_ANON, answer)

    assert card.kind == "message"
    assert card.question_id == 5
    assert card.headline == headline


def test_action_or_sql_without_data_is_the_failure_line() -> None:
    # An action with no field and no form, or an SQL answer with no table, shows the failure line, never a blank card.
    for outcome in ("action", "sql"):
        card = card_of(_ANON, _answer(outcome))
        assert card.kind == "message"
        assert card.headline == "Хариулт авч чадсангүй. Дахин оролдоно уу."


def test_unknown_table_status_is_treated_as_denied() -> None:
    ta = _table("ask", count=None, ask=None, not_applied=("Хэлтэс олдсонгүй.",))
    card = card_of(_ANON, _answer("table", table=ta))

    assert card.question_id == 5
    assert card.headline == ""
    assert card.choices == []
    assert card.not_applied == ["Хэлтэс олдсонгүй."]


# --- card_of: the field, leave and SQL cards (task 1c) ---

FIELD_KEY = "private_phone"  # a real field of the registry, so a pick's rows get their addresses
_CHOOSE = "Аль ажилтан бэ?"


def _action(*, field: FieldAnswer | None = None, leave: LeaveFormAnswer | None = None) -> Answer:
    return Answer(
        outcome=Outcome.ACTION,
        entry=None,
        also=None,
        lead="",
        field=field,
        leave=leave,
        tool="field" if field is not None else "leave_form",
        question_id=5,
    )


def test_field_value_names_the_person_and_links_the_page() -> None:
    url = field_address(7, FIELD_KEY)
    field = FieldAnswer(
        status="value", people=(_hit(),), field_label="Нөхөн утас", text="99112233", url=url, field_key=FIELD_KEY
    )
    card = card_of(_ANON, _action(field=field))

    assert card.kind == "field"
    assert card.question_id == 5
    assert card.headline == "Нөхөн утас: 99112233"
    assert [(p.name, p.job) for p in card.people] == [("Болд Бат", "Нягтлан · Санхүү")]
    assert len(card.links) == 1
    assert card.links[0].label == "Нээх →"
    assert card.links[0].path == url
    assert card.links[0].open is not None and card.links[0].open.popup is None


def test_field_empty_value_says_not_recorded() -> None:
    field = FieldAnswer(status="empty", people=(_hit(),), field_label="Нөхөн утас", text="", url="/x/")
    card = card_of(_ANON, _action(field=field))

    assert card.kind == "field"
    assert card.headline == "Нөхөн утас: бүртгэгдээгүй байна"


def test_field_who_asks_whose_record() -> None:
    card = card_of(_ANON, _action(field=FieldAnswer(status="who")))

    assert card.kind == "field"
    assert card.headline == "Хэний мэдээллийг?"
    assert card.people == []
    assert card.links == []


def test_field_pick_lists_people_with_capped_links_and_more_flag() -> None:
    people = tuple(_hit(pk=pk, family=f"Нэр{pk}") for pk in range(1, PEOPLE_SHOWN + 3))
    field = FieldAnswer(status="pick", people=people, field_label="Нөхөн утас", field_key=FIELD_KEY)
    card = card_of(_ANON, _action(field=field))

    assert card.kind == "field"
    assert card.people_heading == _CHOOSE
    assert len(card.people) == PEOPLE_SHOWN
    assert card.people_more is True
    assert card.more_note == "Хайлтаа нарийсгаад үзнэ үү."
    first = card.people[0]
    assert first.link is not None
    assert first.link.path == field_address(1, FIELD_KEY)
    assert first.link.open is not None and first.link.open.popup is None
    assert first.link.label == first.name


def test_field_other_status_is_the_failure_line_as_a_message() -> None:
    card = card_of(_ANON, _action(field=FieldAnswer(status="none")))

    assert card.kind == "message"
    assert card.headline == "Хариулт авч чадсангүй. Дахин оролдоно уу."


def test_leave_form_lists_what_was_filled_and_the_open_parts() -> None:
    shared = (("type", "annual"),)
    url = leave_address(7, shared)
    leave = LeaveFormAnswer(
        status="form",
        people=(_hit(),),
        url=url,
        filled=("Төрөл: Ээлжийн амралт",),
        open_parts=("Эхлэх огноо",),
        shared=shared,
    )
    card = card_of(_ANON, _action(leave=leave))

    assert card.kind == "leave"
    assert [(p.name, p.job) for p in card.people] == [("Болд Бат", "Нягтлан · Санхүү")]
    assert card.lines == ["Төрөл: Ээлжийн амралт"]
    assert card.note == "Дараахыг формд өөрөө бөглөнө үү:"
    assert card.open_parts == ["Эхлэх огноо"]
    assert card.links[0].label == "Нээх →"
    assert card.links[0].path == url
    assert card.links[0].open is not None and card.links[0].open.popup == "leave_add"


def test_leave_pick_with_more_people_than_rows_gives_the_narrow_line() -> None:
    people = tuple(_hit(pk=pk, family=f"Нэр{pk}") for pk in range(1, PEOPLE_SHOWN + 2))
    card = card_of(_ANON, _action(leave=LeaveFormAnswer(status="pick", people=people, shared=())))

    assert len(card.people) == PEOPLE_SHOWN
    assert card.people_more is True
    assert card.more_note == "Хайлтаа нарийсгаад үзнэ үү."


def test_field_pick_within_the_cap_has_no_more_note() -> None:
    field = FieldAnswer(status="pick", people=(_hit(pk=1), _hit(pk=2)), field_label="Нөхөн утас", field_key=FIELD_KEY)
    card = card_of(_ANON, _action(field=field))

    assert card.people_more is False
    assert card.more_note == ""


def test_leave_form_without_open_parts_has_no_note() -> None:
    leave = LeaveFormAnswer(status="form", people=(_hit(),), url=leave_address(7, ()), filled=("Төрөл",))
    card = card_of(_ANON, _action(leave=leave))

    assert card.note == ""
    assert card.open_parts == []


def test_leave_pick_links_each_person_to_the_form_as_a_pop_up() -> None:
    shared = (("type", "annual"),)
    leave = LeaveFormAnswer(
        status="pick",
        people=(_hit(pk=1), _hit(pk=2, family="Дорж")),
        shared=shared,
    )
    card = card_of(_ANON, _action(leave=leave))

    assert card.kind == "leave"
    assert card.people_heading == _CHOOSE
    assert [p.name for p in card.people] == ["Болд Бат", "Дорж Бат"]
    assert card.people_more is False
    assert card.more_note == ""
    for person, pk in zip(card.people, (1, 2), strict=True):
        assert person.link is not None
        assert person.link.path == leave_address(pk, shared)
        assert person.link.open is not None and person.link.open.popup == "leave_add"


def _sql_result(
    *,
    rows: tuple[tuple[object, ...], ...] = ((3, "Бат"),),
    columns: tuple[str, ...] = ("Тоо", "Нэр"),
    salary: bool = False,
    question_id: int = 5,
) -> Answer:
    sql = "SELECT COUNT(*) FROM GOV_CHILDREN"
    answer = SqlAnswer(
        status="ok",
        reason="",
        columns=columns,
        rows=rows,
        sql=sql,
        explanation=Explanation(
            views=("GOV_CHILDREN",),
            filters=(),
            group_by=(),
            aggregates=("COUNT(*)",),
            row_count=len(rows),
            warnings=(),
            sql=sql,
        ),
        row_count=len(rows),
        salary=salary,
    )
    return Answer(
        outcome=Outcome.SQL,
        entry=None,
        also=None,
        lead="",
        tool="sql",
        sql=answer,
        sql_status="ok",
        question_id=question_id,
    )


def _workspace(monkeypatch: pytest.MonkeyPatch, allowed: bool) -> list[object]:
    """Patches the workspace gate; returns the list of users it was asked about."""
    seen: list[object] = []

    def gate(user: object) -> bool:
        seen.append(user)
        return allowed

    monkeypatch.setattr("assistant.ws_views.can_use_workspace", gate)
    return seen


def test_sql_card_carries_columns_rows_and_salary_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    _workspace(monkeypatch, False)
    result = _sql_result(rows=((Decimal("1234.50"), "Бат"), (None, "Дорж")), columns=("Цалин", "Нэр"), salary=True)
    card = card_of(_ANON, result)

    assert card.kind == "sql"
    assert card.sql is not None
    assert card.sql.salary is True
    assert card.sql.columns == [("Цалин", True), ("Нэр", False)]
    expected = [[(cell.text, cell.numeric) for cell in row] for row in result.sql_card.rows]
    assert card.sql.rows == expected
    assert card.sql.rows[1][0] == ("—", False)
    assert card.sql.shown == 2
    assert card.sql.total == 2
    assert card.sql.sql == "SELECT COUNT(*) FROM GOV_CHILDREN"
    assert card.note == card.sql.caution == result.sql_card.caution


def test_sql_cell_text_comes_back_raw_and_not_escaped(monkeypatch: pytest.MonkeyPatch) -> None:
    _workspace(monkeypatch, False)
    card = card_of(_ANON, _sql_result(rows=(("<img onerror=x>", "x"),), columns=("Нэр", "Утга")))

    assert card.sql is not None
    assert card.sql.rows[0][0] == ("<img onerror=x>", False)


def test_sql_can_verify_only_for_a_saved_question(monkeypatch: pytest.MonkeyPatch) -> None:
    _workspace(monkeypatch, False)
    assert card_of(_ANON, _sql_result(question_id=0)).can_verify is False
    assert card_of(_ANON, _sql_result(question_id=5)).can_verify is True


def test_sql_without_the_workspace_right_gives_the_lead_headline_and_no_hand_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _workspace(monkeypatch, False)
    card = card_of(_ANON, _sql_result())

    assert len(seen) == 1 and seen[0] is _ANON  # the gate was asked about the same user card_of received
    assert card.workspace_ok is False
    assert card.headline == "Өгөгдлөөс гарсан хариулт"
    assert card.ask_note == ""


def test_sql_with_the_workspace_right_hands_off_to_its_own_page(monkeypatch: pytest.MonkeyPatch) -> None:
    _workspace(monkeypatch, True)
    card = card_of(_ANON, _sql_result())

    assert card.workspace_ok is True
    assert card.sql is not None
    assert card.sql.rows == []  # no rows and no SQL go to the browser on the hand-off branch
    assert card.sql.sql == ""
    assert card.sql.salary is False
    assert card.headline == "Хүснэгт бэлэн боллоо"
    assert card.ask_note == (
        "Хүснэгт энд багтахгүй тул тусдаа хуудсанд нээж харна уу. Тэнд эрэмбэлэх, шүүх, Excel-ээр татах боломжтой."
    )


def test_sql_without_a_saved_question_is_never_a_workspace_hand_off(monkeypatch: pytest.MonkeyPatch) -> None:
    _workspace(monkeypatch, True)
    card = card_of(_ANON, _sql_result(question_id=0))

    assert card.workspace_ok is False
    assert card.headline == "Өгөгдлөөс гарсан хариулт"


def test_sql_card_with_no_rows_keeps_its_salary_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    _workspace(monkeypatch, False)
    card = card_of(_ANON, _sql_result(rows=(), salary=True))

    assert card.kind == "sql"
    assert card.sql is not None
    assert card.sql.rows == []
    assert card.sql.salary is True
