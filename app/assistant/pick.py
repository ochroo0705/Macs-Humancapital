"""The pick and verify services, with no request in the way: a row chosen from a table answer's buttons is settled
without the model or a log row, and the asker marks their own governed SQL answer as correct. The pick and sql_verify
views translate what these return (an answer, a bool) and what they raise (PickError) into HTTP answers."""

from dataclasses import dataclass
from urllib.parse import urlencode

from accounts.models import User
from config.params import id_param

from assistant.answer_card import MAX_BY, clean_query, parse_rest
from assistant.models import HelpQuestion, Outcome, VerifiedQuery
from assistant.prompt import CHART_KINDS, WANTS
from assistant.resolver import LOOKUP_WHERE, LOOKUPS
from assistant.services import Answer
from assistant.tables import can_open_table, table_answer


class PickError(Exception):
    """Raised for every pick input the view answers with 400. The message never says which id exists."""


@dataclass(frozen=True)
class PickInput:
    """The raw strings of a pick, as the view reads them from the request."""

    query: str
    param: str
    id_text: str
    rest: str
    want: str
    chart_kind: str
    chart_by: str


def pick_answer(user: User, data: PickInput) -> Answer:
    """A candidate chosen from an ambiguous table answer: the query gets the chosen row's id, the parts still to settle
    are settled, and the table answer is returned. No model call and no log row."""
    if data.param not in LOOKUPS:
        raise PickError
    number = id_param(data.id_text)
    if number is None:
        raise PickError
    rest = parse_rest(data.rest)
    if rest is None:
        raise PickError
    # The id must be a real row only for a user who may open the table: a user who may not gets the same denied card
    # for any well-formed id, so a 400 never reveals which ids exist.
    if (
        can_open_table(user)
        and not LOOKUPS[data.param]._default_manager.filter(pk=number, **LOOKUP_WHERE.get(data.param, {})).exists()
    ):
        raise PickError
    settled = clean_query(data.query)
    base = "&".join(part for part in (settled, urlencode({data.param: number})) if part)
    ta = table_answer(
        user,
        rest,
        base_query=base,
        want=data.want if data.want in WANTS else "list",
        chart_kind=data.chart_kind if data.chart_kind in CHART_KINDS else "",
        chart_by=data.chart_by[:MAX_BY],
    )
    return Answer(outcome=Outcome.TABLE, entry=None, also=None, lead="", table=ta)


def verify_answer(user: User, question_id_text: str) -> bool:
    """The asker marks their own governed SQL answer as correct: one proposed VerifiedQuery per source question.

    Only the asker, only an answer with outcome SQL and a stored SQL, and only SQL that still passes the checker for
    the asker's catalogue. A second mark for the same answer changes nothing. Every refusal is False."""
    from hr_sql.catalogue import catalogue_for
    from sqlcore.check import CheckError, check_sql

    if not question_id_text.isdecimal():
        return False
    question = (
        HelpQuestion.objects.filter(pk=int(question_id_text), user=user, outcome=Outcome.SQL).exclude(sql="").first()
    )
    if question is None:
        return False
    if VerifiedQuery.objects.filter(source=question).exists():
        return True
    try:
        checked = check_sql(question.sql, catalogue_for(user))
    except CheckError:
        return False
    VerifiedQuery.objects.create(
        question=question.question[:300],
        sql=checked.sql,
        views=",".join(sorted(checked.views))[:200],
        source=question,
        proposed_by=user,
    )
    return True
