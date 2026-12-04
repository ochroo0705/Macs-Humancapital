"""The review rules for the assistant (corrections and verified queries) and their request-free actions.

The Django admin (`assistant/admin.py`) and the React admin call the same functions, so a rule has one home. Nothing
here touches a request or writes a Django message: the actions return an `ActionResult`, and the caller says it.
"""

import json
from typing import TypedDict

import sqlglot
from accounts.models import User
from django.db import transaction
from django.utils import timezone
from sqlcore.firebird import Firebird
from sqlglot import exp

from . import learning
from .entries import ENTRY_BY_KEY
from .models import HelpExample, VerifiedQuery, VerifiedStatus


class ActionResult(TypedDict):
    """What a bulk action did: rows changed, rows left alone, and one reason per refused row.

    `skipped` is always `len(refused)`: a refused row is named in `refused` with its reason."""

    done: int
    skipped: int
    refused: list[str]


# Column names that hold a person's name, and the ones that hold a person's or a record's number (EMP_ID, CHILD_ID ...).
_NAME_COLUMNS = frozenset({"FIRST_NAME", "LAST_NAME", "CHILD_NAME", "CHILD_SURNAME"})


NAME_FLAG_TEXT = "⚠ Нэр"  # the name column of the question log: the question names an employee
SHORT_TEXT = 60  # the lists cut long text to this many characters


def name_warning_text(hits: list[str]) -> str:
    """The warning about employee names in a question, shown on the change page and after a save."""
    return "⚠ Нэр байж магадгүй: " + ", ".join(f"«{hit}»" for hit in hits)


def short_text(text: str) -> str:
    """Text as the lists show it: cut to SHORT_TEXT characters with an ellipsis. The full text stays in the row."""
    return text if len(text) <= SHORT_TEXT else text[:SHORT_TEXT] + "…"


def entry_title_text(row: HelpExample) -> str:
    """A correction's answer as the corrections list shows it: a filter sentence's query, the entry's title, or a note
    when no entry (or no longer an entry) answers."""
    if row.expected:  # a filter sentence: the filter query it should give, cut for the list
        return "Шүүлтүүр: " + short_text(row.expected)
    if not row.entry:
        return "Аль ч хариулт тохирохгүй"
    entry = ENTRY_BY_KEY.get(row.entry)
    return entry.title if entry else "Энэ хариулт байхгүй болсон"


def names_a_person(sql: str) -> bool:
    """True when the SQL compares a name column with a string, or an ..ID column with a whole number, using = IN or
    LIKE (for a number, = and IN only). Such a literal points at one person, and an approved example is shown to other
    askers. Gender and status words and numeric thresholds such as AMOUNT > 1000000 are not refused."""
    root = sqlglot.parse_one(sql, dialect=Firebird)  # the checker has parsed it already: one SELECT
    for node in root.find_all(exp.EQ, exp.In, exp.Like):
        if isinstance(node, exp.In):
            pairs = [(node.this, value) for value in node.expressions]
        elif isinstance(node, exp.Like):
            pairs = [(node.this, node.expression)]
        else:
            pairs = [(node.this, node.expression), (node.expression, node.this)]
        for column, value in pairs:
            if not (isinstance(column, exp.Column) and isinstance(value, exp.Literal)):
                continue
            name = column.name.upper()
            if value.is_string and name in _NAME_COLUMNS:
                return True
            if value.is_number and not isinstance(node, exp.Like) and name.endswith("ID"):
                return True
    return False


def approval_check(reviewer: User, row: VerifiedQuery) -> tuple[str, str]:
    """Why a proposed query may not be approved (the reason, or "" when it may), and the views it uses now.

    The SQL is checked again against the PROPOSER's current catalogue, so a right lost since the proposal counts. The
    question must name no employee, the SQL must name no person (see `names_a_person`), and the reviewer must not be
    the proposer."""
    from hr_sql.catalogue import catalogue_for  # lazy: the governed catalogue loads the HR descriptions
    from sqlcore.check import CheckError, check_sql

    # needs native read
    if row.proposed_by_id is not None and row.proposed_by_id == reviewer.pk:
        return "өөрийн саналыг өөрөө батлах боломжгүй", ""
    # needs native read
    if learning.name_hits(row.question):
        return "асуултад ажилтны нэр байна", ""
    if row.proposed_by is None:
        return "санал болгосон хүн байхгүй", ""  # needs native read
    try:
        checked = check_sql(row.sql, catalogue_for(row.proposed_by))
    except CheckError:
        return "SQL одоо шалгалтад тэнцэхгүй байна", ""  # needs native read
    # needs native read
    if names_a_person(row.sql):
        return "SQL-д тодорхой ажилтны нэр эсвэл дугаар заасан байна", ""
    return "", ",".join(sorted(checked.views))[:200]


def approve_rows(reviewer: User, ids: list[int]) -> ActionResult:
    """Approve each proposed row in `ids` that passes `approval_check`, one save per row. Refused rows are listed with
    their reason and the rest still proceed. Rows that are not proposed (already approved, rejected) are left out."""
    done = 0
    refused: list[str] = []
    for row in VerifiedQuery.objects.filter(pk__in=ids, status=VerifiedStatus.PROPOSED).select_related("proposed_by"):
        problem, views = approval_check(reviewer, row)
        if problem:
            refused.append(f"#{row.pk} ({problem})")
            continue
        row.status = VerifiedStatus.APPROVED
        row.views = views
        row.reviewed_by = reviewer
        row.reviewed_at = timezone.now()
        row.save(update_fields=["status", "views", "reviewed_by", "reviewed_at"])
        done += 1
    return {"done": done, "skipped": len(refused), "refused": refused}


def reject_rows(reviewer: User, ids: list[int]) -> ActionResult:
    """Reject each proposed row in `ids`, all in one transaction. Rows that are not proposed are left out."""
    done = 0
    with transaction.atomic():
        for row in VerifiedQuery.objects.filter(pk__in=ids, status=VerifiedStatus.PROPOSED):
            row.status = VerifiedStatus.REJECTED
            row.reviewed_by = reviewer
            row.reviewed_at = timezone.now()
            row.save(update_fields=["status", "reviewed_by", "reviewed_at"])
            done += 1
    return {"done": done, "skipped": 0, "refused": []}


def activate_examples(ids: list[int]) -> ActionResult:
    """Switch on each inactive row in `ids` that passes `learning.check`. Rows are checked one by one, so a row switched
    on here counts against the rows after it. Rows that are already active are left out."""
    done = 0
    refused: list[str] = []
    for row in HelpExample.objects.filter(pk__in=ids, active=False).order_by("created_at", "pk"):
        problems = learning.check(
            row.question, row.entry, row.kind, active=True, exclude_pk=row.pk, expected=row.expected
        )
        if problems:
            refused.append(f"«{row.question}» ({problems[0]})")
            continue
        row.active = True
        row.save(update_fields=["active", "changed_at"])
        done += 1
    return {"done": done, "skipped": len(refused), "refused": refused}


def deactivate_examples(ids: list[int]) -> ActionResult:
    """Switch off each active row in `ids`. Rows are saved one by one, not with `update()`: the audit receivers only run
    on a save (spec §4). Already inactive rows are not counted."""
    done = 0
    with transaction.atomic():
        for row in HelpExample.objects.filter(pk__in=ids, active=True):
            row.active = False
            row.save(update_fields=["active", "changed_at"])
            done += 1
    return {"done": done, "skipped": 0, "refused": []}


def export_examples(ids: list[int]) -> tuple[str, bytes]:
    """The rows in `ids` as a JSON file for review (see `learning.export_payload`): the file name and the body."""
    body = json.dumps(learning.export_payload(HelpExample.objects.filter(pk__in=ids)), ensure_ascii=False)
    name = f"assistant_export_{timezone.localdate():%Y-%m-%d}.json"
    return name, body.encode("utf-8")
