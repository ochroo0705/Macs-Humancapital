"""The answer card: the plain data one answer shows in the panel, and the helpers that read the cleaned inputs a pick or
a follow-up sends back. Nothing here reads a request or a model object; `card_of` builds the card from a services.Answer
and the user, and the views and the card builders call the helpers.

Here are the cleaned address query, the parts still to settle, the pick buttons of a table ask, the chart button of a
list, and the card builder `card_of`, which builds the entry, table, field, leave, SQL and message cards."""

import json
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from accounts.models import User
from django.core.exceptions import TooManyFieldsSent
from django.http import QueryDict
from django.urls import reverse
from django.utils import timezone
from employees.palette import PersonHit
from employees.services.palette_rows import PaletteOpen, open_target
from reports.filters import parse_filters, to_query
from reports.layouts import offered_layouts
from reports.staff_list import REPORT
from reports.table import allowed_columns, usable_filters

from assistant.actions import field_address, leave_address
from assistant.models import Outcome
from assistant.people import PEOPLE_SHOWN
from assistant.plan import Part
from assistant.prompt import CHART_KINDS
from assistant.tables import MAX_BASE, TableAnswer

if TYPE_CHECKING:  # services loads the whole answer pipeline; only the type is needed here
    from assistant.services import Answer

# The earlier answer's address query (prev, or a pick's query) is ignored above this length. It is the same cap as the
# one tables.py applies to a base query: a percent-encoded rules value makes the query longer than a plain one.
MAX_PREV = MAX_BASE
MAX_REST = 12  # the parts still to settle after a pick, as the plan allows
MAX_VALUE = 200  # one value of a rest part is cut above this length
MAX_BY = 60  # the chart grouping key is cut to this length (as the plan cuts it)


@dataclass(frozen=True)
class CardLink:
    path: str  # the link's address (a relative path, checked by the page before it is drawn as a link)
    label: str
    open: PaletteOpen | None  # where the link opens (a pop-up or a page), from palette_rows.open_target


@dataclass(frozen=True)
class CardPerson:
    name: str
    job: str  # position and department, joined with " · "; "" when both are empty
    initials: str
    left: bool  # the person has left the organisation
    link: CardLink | None


@dataclass(frozen=True)
class PickBody:
    """The body a pick button sends back: the same fields the pick view reads."""

    query: str
    param: str
    id: int
    rest: list[tuple[str, str]]  # the parts still to settle, as (param, value) pairs
    want: str
    chart_kind: str
    chart_by: str


@dataclass(frozen=True)
class CardChoice:
    name: str
    pick: PickBody


@dataclass(frozen=True)
class SqlBlock:
    salary: bool  # the answer shows salary figures
    columns: list[tuple[str, bool]]  # (column title, is a salary column)
    rows: list[list[tuple[str, bool]]]  # (cell text, is a salary cell)
    shown: int  # rows shown
    total: int  # rows the query returned
    sql: str  # the checked SQL text
    caution: str


@dataclass(frozen=True)
class AnswerCard:
    kind: str  # entry | table | field | leave | sql | message
    question_id: int = 0
    context: str | None = None
    headline: str = ""
    lines: list[str] = field(default_factory=list)
    note: str = ""
    chips: list[str] = field(default_factory=list)
    people: list[CardPerson] = field(default_factory=list)
    people_more: bool = False
    links: list[CardLink] = field(default_factory=list)
    choices: list[CardChoice] = field(default_factory=list)
    not_applied: list[str] = field(default_factory=list)
    sql: SqlBlock | None = None
    workspace_ok: bool = False
    can_verify: bool = False
    people_heading: str = ""  # the line above a person-bound entry's several people rows
    hint: str = ""  # the line under the note when a person-bound entry names nobody
    ask_note: str = ""  # the line under a table ask's buttons
    ask_more: str = ""  # the line under a table ask when there were more candidates than buttons
    open_parts: list[str] = field(default_factory=list)  # a leave form's parts the person fills in by hand
    more_note: str = ""  # the line under a field or leave pick when there were more people than rows
    lead: str = ""  # an entry's lead: the one line drawn above its numbered steps (lines hold the steps only)


def clean_query(raw: str) -> str:
    """An address query sent back by the page: kept only when it is short enough and parses as a query string.
    Anything else is ignored (it is never trusted; the table keeps only what this user may use anyway)."""
    if len(raw) > MAX_PREV:
        return ""
    try:
        QueryDict(raw)
    except (TooManyFieldsSent, ValueError, UnicodeError):
        return ""
    return raw


def parse_rest(raw: str) -> list[Part] | None:
    """The parts still to settle: a JSON list of [param, value] pairs, at most MAX_REST. None if the shape is wrong."""
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):  # deeply nested input is a bad request, not a server error
        return None
    if not isinstance(data, list) or len(data) > MAX_REST:
        return None
    parts: list[Part] = []
    for item in data:
        if not (
            isinstance(item, list)
            and len(item) == 2
            and all(isinstance(value, str) and len(value) <= MAX_VALUE for value in item)
        ):
            return None
        parts.append(Part(param=item[0], value=item[1]))
    return parts


def choices_of(ta: TableAnswer) -> list[CardChoice]:
    """The buttons of an ask: one per candidate, each with the body the pick view reads. Empty for any other status."""
    if ta.status != "ask" or ta.ask is None:
        return []
    rest = [(part.param, part.value) for part in ta.rest]
    return [
        CardChoice(
            name=candidate.name,
            pick=PickBody(
                query=ta.query,
                param=ta.ask.param,
                id=candidate.id,
                rest=rest,
                want=ta.want,
                chart_kind=ta.chart_kind,
                chart_by=ta.chart_by,
            ),
        )
        for candidate in ta.ask.candidates
    ]


def chart_of(user: User, ta: TableAnswer) -> dict[str, str] | None:
    """The chart button of a list answer that asks for a chart: the staff report's own chart layout on the answer's
    filters (`url`), with the grouping column's label and the chart type's name for the description. None for a count
    or a plain list, for a grouping the user may not see, and for a user who is not offered the chart layout."""
    if ta.status != "list" or ta.want != "chart" or ta.chart_kind not in CHART_KINDS:
        return None
    column = next((c for c in allowed_columns(REPORT, user) if c.key == ta.chart_by), None)
    if column is None or column.key not in REPORT.group_options or "chart" not in offered_layouts(REPORT, user):
        return None
    pie = ta.chart_kind == "pie"
    f = usable_filters(REPORT, user, parse_filters(QueryDict(ta.query)))
    params = to_query(
        replace(f, columns=(), sort="", group="", layout="chart", lby=column.key, lchart="donut" if pie else "")
    )
    return {
        "url": f"{reverse('reports:report', args=[REPORT.key])}?{params}",
        "label": column.label,
        "kind": "дугуй" if pie else "багана",
    }


# The failure lines, copied verbatim from assistant/templates/assistant/_answer.html.
_NO_ANSWER = "Энэ асуултад хариулт олдсонгүй. Асуултаа өөрөөр бичээд үзнэ үү."
_ERROR = "Хариулт авч чадсангүй. Дахин оролдоно уу."
_LIMITED = "Нэг цагт 20-оос олон асуулт асуух боломжгүй. Түр хүлээгээд дахин оролдоно уу."
# The AI proxy's limit: {time} is the reset time, HH:MM in Asia/Ulaanbaatar. Wording provisional (UI_RULES review).
_PROXY_LIMIT = "Хиймэл оюуны хязгаар дүүрсэн байна. {time} цагт дахин ашиглах боломжтой."
# Used when the reset falls on a later local day: {date} is YYYY-MM-DD. Wording provisional (UI_RULES review).
_PROXY_LIMIT_DATED = "Хиймэл оюуны хязгаар дүүрсэн байна. {date} {time} цагт дахин ашиглах боломжтой."
_LOCAL_TIME = ZoneInfo("Asia/Ulaanbaatar")
_SQL_LINES = {
    "off": "Энэ боломж одоогоор идэвхгүй байна. Байгууллагын тохиргооноос асаана.",
    "unavailable": "Энэ асуултад өгөгдлөөс хариулах боломжгүй байна.",
    "refused": "Энэ асуултад өгөгдлөөс найдвартай хариулж чадсангүй. Асуултаа тодруулаад үзнэ үү.",
}
# The entry card's lines, from the same template.
_PERSON_HINT = "Ажилтныг жагсаалтаас олж нээнэ үү."
_CHOOSE_PERSON = "Аль ажилтан бэ?"  # the heading above the people rows (_answer.html)
_OPEN = "Нээх →"
_MORE_PEOPLE = "… бусад"
# The table card's lines, from _table_answer.html.
_TABLE_NONE = "Хэн ч олдсонгүй. Шүүлтүүрээ багасгаад үзнэ үү."
_TABLE_ASK_MORE = "Өөр нэр бол асуултаа дэлгэрэнгүй бичнэ үү."
_TABLE_PICK_NOTE = "Сонгосны дараа хүснэгт нээгдэнэ."
_CHART_OPEN = "График нээх →"
_TABLE_OPEN = "Хүснэгт нээх →"
# The action card's lines, from _action_answer.html and _action_rows.html.
_WHO = "Хэний мэдээллийг?"
_NOT_RECORDED = "бүртгэгдээгүй байна"
_MORE_NARROW = "Хайлтаа нарийсгаад үзнэ үү."  # _action_rows.html: shown when a pick has more people than rows
_FORM_OPEN = "Дараахыг формд өөрөө бөглөнө үү:"
# The SQL card's headlines and the hand-off line, from _sql_answer.html.
_SQL_HEADLINE = "Өгөгдлөөс гарсан хариулт"
_SQL_HANDOFF_HEADLINE = "Хүснэгт бэлэн боллоо"
_SQL_HANDOFF_NOTE = (  # needs native read
    "Хүснэгт энд багтахгүй тул тусдаа хуудсанд нээж харна уу. Тэнд эрэмбэлэх, шүүх, Excel-ээр татах боломжтой."
)


def _local(moment: datetime) -> datetime:
    """The moment in Asia/Ulaanbaatar. A naive time is taken as UTC."""
    aware = moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)
    return aware.astimezone(_LOCAL_TIME)


def _limit_line(reset_at: datetime) -> str:
    """The limit line with the reset time as HH:MM in Asia/Ulaanbaatar. When the reset is on a later local day than
    today (the local date of timezone.now()), the line also gives the date as YYYY-MM-DD: not read as tonight."""
    reset = _local(reset_at)
    clock = reset.strftime("%H:%M")
    if reset.date() == _local(timezone.now()).date():
        return _PROXY_LIMIT.format(time=clock)
    return _PROXY_LIMIT_DATED.format(date=reset.date().isoformat(), time=clock)


def _link(path: str, label: str, modal: bool = False) -> CardLink:
    return CardLink(path=path, label=label, open=open_target(path, modal))


def _job(hit: PersonHit) -> str:
    return " · ".join(part for part in (hit.position, hit.department) if part)


def _person_name(hit: PersonHit) -> str:
    return f"{hit.employee.family_name} {hit.employee.given_name}"


def _card_person(hit: PersonHit, link: CardLink | None) -> CardPerson:
    return CardPerson(
        name=_person_name(hit),
        job=_job(hit),
        initials=hit.initials,
        left=hit.left,
        link=link,
    )


def _message(question_id: int, headline: str) -> AnswerCard:
    return AnswerCard(kind="message", question_id=question_id, headline=headline)


def _entry_card(result: "Answer") -> AnswerCard:
    """The card of an answered question: the entry's title, lead and steps, its note, and the people links of a
    person-bound entry (one person opens the page; several are listed) with the primary and «also» links."""
    entry = result.entry
    assert entry is not None  # the caller checks this
    qid = result.question_id
    lead = result.lead or ""
    lines = list(entry.steps)
    people: list[CardPerson] = []
    links: list[CardLink] = []
    people_more = False
    note = entry.note
    heading = ""
    hint = ""
    if entry.person and len(result.people) == 1:
        # One person: the primary link opens the page; the row itself is not repeated, so it has no link of its own.
        hit = result.people[0]
        people = [_card_person(hit, None)]
        links.append(_link(entry.person_url(hit.employee.pk), f"Нээх: {_person_name(hit)} →"))
    elif entry.person and result.people:
        heading = _CHOOSE_PERSON
        shown = result.people[:PEOPLE_SHOWN]
        people = [_card_person(hit, _link(entry.person_url(hit.employee.pk), _person_name(hit))) for hit in shown]
        people_more = len(result.people) > PEOPLE_SHOWN
        if people_more:
            links.append(_link(entry.url(), _MORE_PEOPLE))
    else:
        if entry.person:
            hint = _PERSON_HINT
        links.append(_link(entry.url(), _OPEN, entry.modal))
    if result.also is not None:
        links.append(_link(result.also.url(), f"Эсвэл: {result.also.title} →", result.also.modal))
    return AnswerCard(
        kind="entry",
        question_id=qid,
        headline=entry.title,
        lead=lead,
        lines=lines,
        note=note,
        people=people,
        people_more=people_more,
        links=links,
        people_heading=heading,
        hint=hint,
    )


def _table_headline(ta: TableAnswer, chart: dict[str, str] | None) -> str:
    if ta.count == 0:
        return _TABLE_NONE
    if ta.want == "count":
        return f"{ta.count} хүн байна."
    if chart:
        return f"График нээхэд бэлэн: {ta.count} хүн · {chart['label']} · {chart['kind']}."
    return f"Ажилтны хүснэгт шүүлтүүртэй нээхэд бэлэн: {ta.count} хүн."


def _table_card(user: User, result: "Answer") -> AnswerCard:
    """The card of a staff table answer: a list (count, chips, chart and table links), an ask (the candidate buttons),
    or the not-applied lines alone (a denied answer, and any status this card does not know)."""
    ta = result.table
    assert ta is not None  # the caller checks this
    qid = result.question_id
    not_applied = list(ta.not_applied)
    if ta.status == "list":
        chart = chart_of(user, ta)
        links: list[CardLink] = []
        if chart is not None:
            links.append(_link(chart["url"], _CHART_OPEN))
        links.append(_link(ta.url, _TABLE_OPEN))
        return AnswerCard(
            kind="table",
            question_id=qid,
            context=ta.query,
            headline=_table_headline(ta, chart),
            chips=list(ta.chips),
            links=links,
            not_applied=not_applied,
        )
    if ta.status == "ask" and ta.ask is not None:
        return AnswerCard(
            kind="table",
            question_id=qid,
            headline=f"Аль {ta.ask.label} вэ?",
            ask_note=_TABLE_PICK_NOTE,
            ask_more=_TABLE_ASK_MORE if ta.ask.more else "",
            choices=choices_of(ta),
            not_applied=not_applied,
        )
    return AnswerCard(kind="table", question_id=qid, not_applied=not_applied)


def _row_person(hit: PersonHit, path: str, modal: bool = False) -> CardPerson:
    """One pick row: the person, linked to its own address (no link when the address is empty)."""
    return _card_person(hit, _link(path, _person_name(hit), modal) if path else None)


def _one_person(people: tuple[PersonHit, ...]) -> list[CardPerson]:
    return [_card_person(people[0], None)] if people else []


def _field_card(result: "Answer") -> AnswerCard:
    """The card of a field answer: a value (or an empty value) names its one person and links the page; a pick lists
    its people, each linked to its own row; «who» asks whose record it is. Any other status is the failure line."""
    field_answer = result.field
    assert field_answer is not None  # the caller checks this
    qid = result.question_id
    if field_answer.status == "who":
        return AnswerCard(kind="field", question_id=qid, headline=_WHO)
    if field_answer.status == "pick":
        people = [
            _row_person(hit, field_address(hit.employee.pk, field_answer.field_key))
            for hit in field_answer.people[:PEOPLE_SHOWN]
        ]
        more = len(field_answer.people) > PEOPLE_SHOWN
        return AnswerCard(
            kind="field",
            question_id=qid,
            people=people,
            people_more=more,
            people_heading=_CHOOSE_PERSON,
            more_note=_MORE_NARROW if more else "",
        )
    if field_answer.status in ("value", "empty"):
        return AnswerCard(
            kind="field",
            question_id=qid,
            headline=f"{field_answer.field_label}: {field_answer.text or _NOT_RECORDED}",
            people=_one_person(field_answer.people),
            links=[_link(field_answer.url, _OPEN)],
        )
    return _message(qid, _ERROR)


def _leave_card(result: "Answer") -> AnswerCard:
    """The card of a leave form answer: a pick lists its people, each linked to the form in a pop-up. A form names
    one person, lists what the sentence filled, and lists the parts the person fills in by hand; it links the pop-up."""
    leave = result.leave
    assert leave is not None  # the caller checks this
    qid = result.question_id
    if leave.status == "pick":
        people = [
            _row_person(hit, leave_address(hit.employee.pk, leave.shared), True) for hit in leave.people[:PEOPLE_SHOWN]
        ]
        more = len(leave.people) > PEOPLE_SHOWN
        return AnswerCard(
            kind="leave",
            question_id=qid,
            people=people,
            people_more=more,
            people_heading=_CHOOSE_PERSON,
            more_note=_MORE_NARROW if more else "",
        )
    open_parts = list(leave.open_parts)
    return AnswerCard(
        kind="leave",
        question_id=qid,
        people=_one_person(leave.people),
        lines=list(leave.filled),
        note=_FORM_OPEN if open_parts else "",
        open_parts=open_parts,
        links=[_link(leave.url, _OPEN, True)],
    )


def _action_card(result: "Answer") -> AnswerCard:
    """The card of a field or leave question (the ACTION outcome): the field when the answer has one, else the form."""
    if result.field is not None:
        return _field_card(result)
    if result.leave is not None:
        return _leave_card(result)
    return _message(result.question_id, _ERROR)


def _sql_card(user: User, result: "Answer") -> AnswerCard:
    """The card of a governed SQL answer: the lines saying where the answer came from, and its table (the checker
    already cut it to 100 rows). With the workspace right and a saved question, the headline is the hand-off one and
    the table is opened on its own page. The workspace gate fails closed and never raises."""
    from assistant.ws_views import can_use_workspace  # imported here: ws_views loads the workspace service layer

    qid = result.question_id
    sql = result.sql_card
    if sql is None:
        return _message(qid, _ERROR)
    workspace_ok = bool(qid) and can_use_workspace(user)
    return AnswerCard(
        kind="sql",
        question_id=qid,
        headline=_SQL_HANDOFF_HEADLINE if workspace_ok else _SQL_HEADLINE,
        lines=list(sql.lines),
        note=sql.caution,
        sql=SqlBlock(
            salary=sql.salary,
            columns=[(column.name, column.numeric) for column in sql.columns],
            # The hand-off branch draws no rows and no SQL (the table is on its own page): none are sent to the browser.
            rows=[] if workspace_ok else [[(cell.text, cell.numeric) for cell in row] for row in sql.rows],
            shown=sql.shown,
            total=sql.total,
            sql="" if workspace_ok else sql.sql,
            caution=sql.caution,
        ),
        workspace_ok=workspace_ok,
        can_verify=qid != 0,
        ask_note=_SQL_HANDOFF_NOTE if workspace_ok else "",
    )


def card_of(user: User, result: "Answer") -> AnswerCard:
    """The answer card for one answer: the plain data the panel draws. Nothing is escaped here; the page draws every
    string as text."""
    qid = result.question_id
    if result.outcome == Outcome.ANSWERED and result.entry is not None:
        return _entry_card(result)
    if result.outcome == Outcome.TABLE and result.table is not None:
        return _table_card(user, result)
    if result.outcome == Outcome.ACTION:
        return _action_card(result)
    if result.outcome == Outcome.SQL:
        return _sql_card(user, result)
    if result.outcome == Outcome.NONE:
        if result.tool == "sql":
            return _message(qid, _SQL_LINES.get(result.sql_status, _NO_ANSWER))
        return _message(qid, _NO_ANSWER)
    if result.outcome == Outcome.LIMITED:
        return _message(qid, _LIMITED)
    if result.limit_reset_at is not None:  # only an ERROR answer carries it (services._limit_answer)
        return _message(qid, _limit_line(result.limit_reset_at))
    return _message(qid, _ERROR)
