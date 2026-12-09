"""The workspace tab service: create a tab from a governed SQL answer, keep its versions, undo, rename, close.

A tab keeps checked SQL, never rows. Every change to the SQL is a new version; the oldest versions are dropped past
MAX_VERSIONS. Access to the SQL itself is decided by catalogue_for(user) and check_sql at the moment a tab is made.

Callers fetch a tab with owner=user (WorkspaceTab.objects.get(pk=..., owner=user)); these functions do not check ownership.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from accounts.models import User
from django.db import transaction
from hr_sql.catalogue import catalogue_for
from hr_sql.host import HrHost
from sqlcore.check import CheckError, check_sql
from sqlcore.limits import Limits
from sqlcore.runner import Host, Refused, run_question
from sqlcore.tools import describe_text

from assistant import sqlanswer
from assistant.knownvalues import asker_line, known_values
from assistant.likeprobe import missing_like
from assistant.models import HelpQuestion, Outcome, WorkspaceMessage, WorkspaceTab, WorkspaceVersion
from assistant.providers import LimitReachedError, Provider
from assistant.sqlanswer import (
    MAX_ATTEMPTS,
    NO_VIEWS_REASON,
    NOT_ANSWERABLE_REASON,
    OFF_REASON,
    PROVIDER_REASON,
    UNAVAILABLE_REASON,
)
from assistant.sqlask import SqlReply, ask_refine_sql_reply, ask_sql_reply
from assistant.verified import examples_for
from assistant.ws_chart import chart_spec_from_json, chart_spec_from_reply, chart_spec_to_json
from assistant.ws_kept import MAX_SHOWN, added_null_filters, dropped_columns, dropped_row_limit
from assistant.ws_labels import view_labels
from assistant.ws_limits import MAX_TABS, MAX_VERSIONS
from assistant.ws_run import base_columns, run_count
from assistant.ws_sql import Spec, checked_group, spec_from_json, spec_to_json

logger = logging.getLogger(__name__)

TITLE_MAX = 80  # the tab title column is 80 characters
DEFAULT_TITLE = "Шинэ хүснэгт"  # the title of a tab made without a question


class WorkspaceLimit(Exception):
    """The viewer may not open another tab. The message is for the user."""


def _tab_limit_message() -> str:
    return f"Нээлттэй хүснэгт {MAX_TABS} байна. Нэгийг хаагаад дахин оролдоно уу."


def _lock_owner(user: User) -> None:
    """Serialise tab creation for one viewer. Call once, first, inside transaction.atomic()."""
    User.objects.select_for_update().filter(pk=user.pk).first()


def _ensure_room(user: User) -> None:
    """Refuse when the viewer already keeps MAX_TABS tabs. The caller must hold _lock_owner(user)."""
    if WorkspaceTab.objects.filter(owner=user).count() >= MAX_TABS:
        raise WorkspaceLimit(_tab_limit_message())


def _lock_tab(tab: WorkspaceTab) -> bool:
    """Lock the tab's row until the transaction ends. False when the tab no longer exists. Call inside atomic()."""
    return WorkspaceTab.objects.select_for_update().filter(pk=tab.pk).first() is not None


def tabs_of(user: User) -> list[WorkspaceTab]:
    """The viewer's tabs, oldest first."""
    return list(WorkspaceTab.objects.filter(owner=user).order_by("created_at", "id"))


def open_from_question(user: User, question: HelpQuestion) -> WorkspaceTab:
    """The tab for a governed SQL answer the viewer asked. Reuses the tab already made from that answer.

    Raises PermissionError when the answer is not the viewer's, is not an SQL answer, has no SQL, or its SQL no
    longer passes the checker for the viewer's catalogue (nothing is created then). Raises WorkspaceLimit past
    MAX_TABS; the reuse check comes first, so an existing tab can always be opened.
    """
    if question.user_id != user.pk or question.outcome != Outcome.SQL or not question.sql:
        raise PermissionError("Энэ асуултыг нээх эрхгүй.")
    with transaction.atomic():
        # Lock the owner before the reuse lookup: otherwise two requests for the same answer can both miss the lookup
        # and each create a tab. The lock is taken once here; _ensure_room only counts.
        _lock_owner(user)
        existing = WorkspaceTab.objects.filter(owner=user, source=question).first()
        if existing is not None:
            return existing
        try:
            checked = check_sql(question.sql, catalogue_for(user))
        except CheckError as exc:
            raise PermissionError("Энэ асуултын SQL одоо ашиглах эрхгүй байна.") from exc
        _ensure_room(user)
        tab = WorkspaceTab.objects.create(
            owner=user,
            title=question.question[:TITLE_MAX],
            source=question,
        )
        WorkspaceVersion.objects.create(
            tab=tab, question=question.question, sql=checked.sql, settings="", labels=question.sql_labels
        )
    return tab


def new_tab(user: User, title: str = DEFAULT_TITLE) -> WorkspaceTab:
    """A tab with no version yet. Raises WorkspaceLimit past MAX_TABS."""
    with transaction.atomic():
        _lock_owner(user)
        _ensure_room(user)
        return WorkspaceTab.objects.create(owner=user, title=title[:TITLE_MAX])


def add_version(
    tab: WorkspaceTab, question: str, sql: str, settings: str = "", labels: str = "", chart: str = ""
) -> WorkspaceVersion:
    """Save a new current version of the tab. Drops the oldest versions beyond MAX_VERSIONS.

    `sql` must be a CheckedQuery.sql, that is, the output of check_sql for the viewer's catalogue. Callers must never
    pass raw model or user text here. Running the saved SQL re-checks it anyway. `chart` must be the output of
    chart_spec_to_json (never raw model text).
    """
    with transaction.atomic():
        _lock_tab(tab)
        version = WorkspaceVersion.objects.create(
            tab=tab, question=question, sql=sql, settings=settings, labels=labels, chart=chart
        )
        stale = list(
            tab.versions.order_by("-id").values_list("id", flat=True)[MAX_VERSIONS:]
        )
        if stale:
            WorkspaceVersion.objects.filter(pk__in=stale).delete()
        tab.save(update_fields=["updated_at"])
    return version


def undo(tab: WorkspaceTab) -> WorkspaceVersion | None:
    """Go back one version: delete the current version when the tab has more than one. A tab keeps its first version.

    Returns the version that is current afterwards, or None when the tab has no version.
    """
    with transaction.atomic():
        _lock_tab(tab)
        current = tab.current()
        if current is None:
            return None
        if tab.versions.count() > 1:
            current.delete()
            tab.save(update_fields=["updated_at"])
            return tab.current()
        return current


def rename(tab: WorkspaceTab, title: str) -> None:
    """Change the tab's title (cut to TITLE_MAX characters)."""
    with transaction.atomic():
        _lock_tab(tab)
        tab.title = title[:TITLE_MAX]
        tab.save(update_fields=["title", "updated_at"])


def close(tab: WorkspaceTab) -> None:
    """Delete the tab and its versions and messages. A tab that is already gone is left alone (no error)."""
    with transaction.atomic():
        if not _lock_tab(tab):
            return
        tab.delete()


REFINED_TEXT = "Хүснэгтийг шинэчиллээ."  # the assistant's line after a refinement that worked, when no count is known
UNDONE_TEXT = "Өмнөх хувилбар руу буцлаа."  # the assistant's line after an undo, when no count is known
ROW_UNIT = "мөр"
DROPPED_NOTE = " Анхаар: "  # the plain-words note (what it is about follows); no SQL is ever shown to the viewer
DROPPED_ABOUT = "Өмнөх шүүлтүүр ({names}) шинэ хүснэгтэд хэвээр үлдээгүй байж магадгүй."
DROPPED_ABOUT_UNNAMED = "Өмнөх шүүлтүүрийн нэг нь шинэ хүснэгтэд хэвээр үлдээгүй байж магадгүй."
DROPPED_LIMIT = "Өмнөх хүснэгт зөвхөн эхний мөр(үүд)ийг харуулж байсан, одоо бүх мөрийг харуулж байж магадгүй."
DROPPED_UNDO = " Буруу бол «Буцаах» дарна уу."
EMPTY_LOST = " Анхаар: {names} хоосон {count} мөр хасагдлаа." + DROPPED_UNDO
EMPTY_LOST_UNNAMED = " Анхаар: утга нь хоосон {count} мөр хасагдлаа." + DROPPED_UNDO
ADDED_COLUMNS = " Нэмсэн багана: {names}."
REMOVED_COLUMNS = " Хассан багана: {names}."
# The words with which a viewer asks to leave out the rows that have no value; without one, a new «IS NOT NULL» is
# not wanted (a refinement that only adds a column keeps every row).
EXCLUDE_WORDS = ("зөвхөн", "хас", "бүртгэлтэй", "хоосон биш", "тэдгээрээс", "only", "exclude", "without")
NULL_FILTER_REFUSAL = (
    "The new query added a condition that requires {names} to be filled in (IS NOT NULL). The instruction did not ask "
    "to leave out the people with no value, so every row of the current query must stay: remove that condition and "
    "leave the value empty for them."
)
# Reasons are English (log and result). Each one that the viewer can be told about has a Mongolian stored line.
CHANGED_REASON = "The table changed while you were asking."
TAB_GONE_REASON = "The table was closed while you were asking."
BASE_REASON = "The saved query cannot be run for you any more."
ERROR_REASON = "The refinement failed unexpectedly."
CHANGED_LINE = "Хүснэгт хооронд өөрчлөгдсөн байна. Дахин илгээнэ үү."
PROVIDER_LINE = "Асуултад одоогоор хариулах боломжгүй байна. Дахин оролдоно уу."
NOT_ANSWERABLE_LINE = "Харах боломжтой өгөгдлөөр энэ асуултад хариулах боломжгүй байна."
REFUSED_LINE = "Хүснэгтийг шинэчлэх боломжгүй байна. Асуултаа өөрөөр томъёолж үзнэ үү."
BASE_LINE = "Хадгалсан хүснэгтийн асуулга танд одоо ажиллахгүй байна. Шинэ хүснэгт нээнэ үү."
OFF_LINE = "Өгөгдлөөс хариулт авах боломж одоо унтраалттай байна."
UNAVAILABLE_LINE = "Өгөгдөлд одоо хандах боломжгүй байна."
NO_VIEWS_LINE = "Таны харах өгөгдлийн хүснэгт алга байна."
ERROR_LINE = "Алдаа гарлаа. Дахин оролдоно уу."
# The central AI proxy's usage limit. The reason carries the reset time ("limit_reached:<ISO time>") so _stored_line can
# tell the viewer when to come back; the stored line is answer_card's limit line, the same one the assistant card shows.
LIMIT_REASON_PREFIX = "limit_reached:"
LIMIT_LINE_START = "Хиймэл оюуны хязгаар дүүрсэн байна."


@dataclass(frozen=True)
class RefineResult:
    status: str  # "ok", "refused", "off" or "unavailable"
    reason: str  # "" when ok; an English reason otherwise
    version: WorkspaceVersion | None  # the new current version when ok; None otherwise
    total: int | None = None  # how many rows the new version has, when ok and the count could be run


def refined_line(before: int | None, after: int | None) -> str:
    """The assistant's line after a refinement that worked: it names the row counts when they are known, so a result
    that went to zero rows is not reported in the same words as one that did not."""
    if after is None:
        return REFINED_TEXT
    if before is None:
        return f"{REFINED_TEXT[:-1]}: {after} {ROW_UNIT} байна."
    if before == after:
        return REFINED_TEXT
    return f"{REFINED_TEXT[:-1]}: {before} {ROW_UNIT} байсан, одоо {after} {ROW_UNIT} байна."


def dropped_note(
    old_sql: str,
    new_sql: str,
    before: int | None,
    after: int | None,
    labels: dict[str, str] | None = None,
) -> str:
    """A plain-words sentence for the assistant's line when the refined query lost a condition the old one had and
    shows at least as many rows (a narrower result is what an added condition does, so it is not flagged). It names
    what the lost condition was about by the column labels (never SQL); a column without a label is left out, and a
    note with no label at all says only that a filter may be gone. "" when nothing is lost."""
    if before is not None and after is not None and after < before:
        return ""
    if dropped_row_limit(old_sql, new_sql) and (before is None or after is None or after > before):
        return DROPPED_NOTE + DROPPED_LIMIT + DROPPED_UNDO
    names = dropped_columns(old_sql, new_sql)
    if not names:
        return ""
    shown = list(dict.fromkeys(labels[name] for name in names if labels and name in labels))[:MAX_SHOWN]
    about = DROPPED_ABOUT.format(names=", ".join(shown)) if shown else DROPPED_ABOUT_UNNAMED
    return DROPPED_NOTE + about + DROPPED_UNDO


def failed_turns_removed(messages: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """The chat lines the model should see: a viewer line that got only a failure line back is left out with that
    line, so a retry does not show the model the same question twice and the failure text is not data to it."""
    fail = {PROVIDER_LINE, NOT_ANSWERABLE_LINE, REFUSED_LINE, BASE_LINE, OFF_LINE, UNAVAILABLE_LINE, NO_VIEWS_LINE}
    fail |= {CHANGED_LINE, ERROR_LINE}
    kept: list[tuple[str, str]] = []
    for role, text in messages:
        if role == "assistant" and (text in fail or text.startswith(LIMIT_LINE_START)):
            if kept and kept[-1][0] == "user":
                kept.pop()
            continue
        kept.append((role, text))
    return kept


def undone_line(total: int | None, unit: str = ROW_UNIT) -> str:
    """The assistant's line after an undo, with the row (or group) count of the version that is current again."""
    return UNDONE_TEXT if total is None else f"{UNDONE_TEXT[:-1]}: {total} {unit}."


def _total(user: object, sql: str, governed: Host, settings: str = "") -> tuple[int | None, str]:
    """How many rows the saved SQL gives the viewer under the saved filters, and the unit word. A grouped table shows
    every row, so it counts rows too. The count is None when it cannot be run; a line is then written without a
    number. Never raises."""
    try:
        base = base_columns(user, sql, host=governed)
        if base.status != "ok":
            return None, ROW_UNIT
        spec = spec_from_json(settings, base.columns)
        return run_count(user, sql, base.columns, spec, host=governed), ROW_UNIT
    except Exception as error:
        logger.warning("workspace count failed (%s)", type(error).__name__)
        return None, ROW_UNIT


def note_undo(user: User, tab: WorkspaceTab, version: WorkspaceVersion, host: Host | None = None) -> None:
    """Store the assistant's line that says an undo happened, so the chat log does not end on the undone exchange.
    A tab closed meanwhile stores nothing."""
    total, unit = _total(user, version.sql, host if host is not None else HrHost(), version.settings)
    with transaction.atomic():
        if not _lock_tab(tab):
            return
        WorkspaceMessage.objects.create(tab=tab, role=WorkspaceMessage.Role.ASSISTANT, text=undone_line(total, unit))


def _stored_line(status: str, reason: str) -> str:
    """The Mongolian assistant line stored for an outcome. The English reason is never stored."""
    if status == "ok":
        return REFINED_TEXT
    if reason.startswith(LIMIT_REASON_PREFIX):
        from assistant.answer_card import _limit_line  # lazy: answer_card imports the services layer

        try:
            return _limit_line(datetime.fromisoformat(reason[len(LIMIT_REASON_PREFIX) :]))
        except ValueError:
            return PROVIDER_LINE
    lines = {
        PROVIDER_REASON: PROVIDER_LINE,
        NOT_ANSWERABLE_REASON: NOT_ANSWERABLE_LINE,
        OFF_REASON: OFF_LINE,
        UNAVAILABLE_REASON: UNAVAILABLE_LINE,
        NO_VIEWS_REASON: NO_VIEWS_LINE,
        CHANGED_REASON: CHANGED_LINE,
        BASE_REASON: BASE_LINE,
        ERROR_REASON: ERROR_LINE,
    }
    return lines.get(reason, REFUSED_LINE)


def _store_line(tab: WorkspaceTab, text: str) -> bool:
    """Store the viewer's line in its own transaction, before any model call. False when the tab no longer exists."""
    with transaction.atomic():
        if not _lock_tab(tab):
            return False
        WorkspaceMessage.objects.create(tab=tab, role=WorkspaceMessage.Role.USER, text=text)
    return True


def _finish(
    tab: WorkspaceTab,
    text: str,
    status: str,
    reason: str,
    sql: str,
    base_pk: int | None,
    first_build: bool,
    ok_line: str = REFINED_TEXT,
    total: int | None = None,
    labels: str = "",
    settings: str = "",
    chart: str = "",
) -> RefineResult:
    """Store the new version when ok, then the assistant's line: one transaction under the tab's row lock.

    base_pk is the current version the refinement was made from (None for an empty tab). When the tab's current
    version changed while the model was asked, the refinement is refused and no version is added (lost-update guard).
    When the tab was closed meanwhile, nothing is stored. A failed refinement adds no version. The first build takes
    the question as the title when the title, re-read under the lock, is still the default.
    """
    version = None
    with transaction.atomic():
        if not _lock_tab(tab):
            return RefineResult(status="refused", reason=TAB_GONE_REASON, version=None)
        if status == "ok":
            latest = tab.versions.order_by("-id").values_list("id", flat=True).first()
            if latest != base_pk:
                status, reason = "refused", CHANGED_REASON
            else:
                version = add_version(tab, text, sql, settings=settings, labels=labels, chart=chart)
                title = WorkspaceTab.objects.values_list("title", flat=True).get(pk=tab.pk)
                if first_build and title == DEFAULT_TITLE:
                    rename(tab, text)
        WorkspaceMessage.objects.create(
            tab=tab,
            role=WorkspaceMessage.Role.ASSISTANT,
            text=ok_line if status == "ok" else _stored_line(status, reason),
        )
    ok = status == "ok"
    return RefineResult(status=status, reason="" if ok else reason, version=version, total=total if ok else None)


def _give_up(tab: WorkspaceTab, text: str, base_pk: int | None) -> RefineResult:
    """The refinement failed after the viewer's line was stored: one generic assistant line, no version."""
    try:
        return _finish(tab, text, "refused", ERROR_REASON, "", base_pk, first_build=False)
    except Exception as error:
        logger.warning("refine_tab: could not store the failure (%s)", type(error).__name__)
        return RefineResult(status="refused", reason=ERROR_REASON, version=None)


def _checked_chart(raw: dict[str, Any], columns: tuple[str, ...], keep: str) -> str:
    """The chart JSON to save with a result. The model's chart when it is valid; "" for {"type": "none"}; "" when the
    model gave a chart that is not valid; otherwise the kept chart (keep) re-checked against the result's columns, ""
    when it no longer fits."""
    parsed = chart_spec_from_reply(raw, columns)
    if parsed == "none":
        return ""
    if parsed is not None:
        return chart_spec_to_json(parsed)
    if raw:
        return ""
    return chart_spec_to_json(chart_spec_from_json(keep, columns))


def _attempts(
    user: object,
    governed: Host,
    ask: Callable[[str], SqlReply],
    keep: str = "",
    check: Callable[[str], str] | None = None,
) -> tuple[str, str, str, str, str, str]:
    """Ask the model for SQL and validate it with run_question (one row allowed), at most MAX_ATTEMPTS times.

    `ask` takes the refusal text of the previous attempt ("" the first time). Returns (status, reason, checked sql,
    labels, group, chart): the labels are the model's column headings as JSON text, group the column the table shows
    its rows under (checked_group), and chart the checked chart JSON (_checked_chart; `keep` is the chart open now).
    All of them are kept only for the attempt that worked ("" else).
    A provider failure or an empty reply stops at once; only a checker or run refusal is fed back. `check`, when given,
    takes the checked SQL and returns a refusal text ("" when fine): it is fed back like a refusal, while an attempt is
    left, and never blocks the last attempt.
    """
    refusal = ""
    for _attempt in range(MAX_ATTEMPTS):
        try:
            reply = ask(refusal)
        except LimitReachedError as error:  # before Exception: the viewer is told when the limit resets
            logger.warning("refine_tab: the AI proxy limit is reached")
            return "refused", f"{LIMIT_REASON_PREFIX}{error.reset_at.isoformat()}", "", "", "", ""
        except Exception as error:
            # Only the exception type is logged: its message can carry keys or payloads. Never shown to the viewer.
            logger.warning("refine_tab: provider call failed (%s)", type(error).__name__)
            return "refused", PROVIDER_REASON, "", "", "", ""
        if not reply.sql.strip():
            return "refused", NOT_ANSWERABLE_REASON, "", "", "", ""
        outcome = run_question(governed, user, reply.sql, Limits(max_rows=1))
        if isinstance(outcome, Refused):
            refusal = outcome.reason
            logger.warning("refine_tab: attempt %d refused (%s) sql=%r", _attempt + 1, refusal, reply.sql)
            continue
        if _attempt + 1 < MAX_ATTEMPTS:  # one more try when a LIKE matches nothing (likeprobe.py); never blocks
            missed = missing_like(governed, user, outcome.query.sql)
            if missed:
                refusal = missed
                continue
            problem = check(outcome.query.sql) if check is not None else ""
            if problem:
                refusal = problem
                continue
        columns = tuple(outcome.result.columns)
        group = checked_group(outcome.query.sql, columns, reply.group_by)
        chart = _checked_chart(reply.chart, columns, keep)
        return "ok", "", outcome.query.sql, json.dumps(reply.labels, ensure_ascii=False), group, chart
    return "refused", refusal or NOT_ANSWERABLE_REASON, "", "", "", ""


def _carried_labels(old: str, new: str) -> str:
    """The previous version's labels with the new ones on top, as JSON text. A refinement often leaves out labels it
    did not change; a stale key is harmless, as only the result's own columns are looked up. Bad JSON counts as {}."""

    def parsed(text: str) -> dict[str, str]:
        try:
            value = json.loads(text) if text else {}
        except ValueError:
            return {}
        return {str(k): str(v) for k, v in value.items()} if isinstance(value, dict) else {}

    return json.dumps({**parsed(old), **parsed(new)}, ensure_ascii=False)


def _null_filter_check(old_sql: str, text: str) -> Callable[[str], str]:
    """A check for _attempts: the refined query must not newly require a column to be filled in, unless the viewer's
    line asks to leave out the rows with no value."""
    wanted = any(word in text.lower() for word in EXCLUDE_WORDS)

    def check(sql: str) -> str:
        names = added_null_filters(old_sql, sql)
        if wanted or not names:
            return ""
        return NULL_FILTER_REFUSAL.format(names=", ".join(names))

    return check


def column_note(old: tuple[str, ...], new: tuple[str, ...], labels: str) -> str:
    """«Нэмсэн багана: Нас.» / «Хассан багана: …»: the columns that came or went, by their headings. A column the
    model gave no heading shows by its name. "" when the columns are the same."""
    try:
        heading = {str(k): str(v) for k, v in json.loads(labels or "{}").items()}
    except (ValueError, AttributeError):
        heading = {}
    added = [heading.get(name, name) for name in new if name not in old]
    removed = [heading.get(name, name) for name in old if name not in new]
    note = ADDED_COLUMNS.format(names=", ".join(added[:MAX_SHOWN + 2])) if added else ""
    return note + (REMOVED_COLUMNS.format(names=", ".join(removed[:MAX_SHOWN + 2])) if removed else "")


def empty_lost_note(old_sql: str, new_sql: str, before: int | None, after: int | None, labels: dict[str, str]) -> str:
    """The plain-words note when the refined query newly requires a column to be filled in and rows went: names the
    column by its label. "" when no such condition was added or no rows went."""
    if before is None or after is None or after >= before:
        return ""
    names = added_null_filters(old_sql, new_sql)
    if not names:
        return ""
    shown = list(dict.fromkeys(labels[name] for name in names if name in labels))
    if not shown:
        return EMPTY_LOST_UNNAMED.format(count=before - after)
    return EMPTY_LOST.format(names=", ".join(f"«{label}»" for label in shown), count=before - after)


def refine_tab(
    user: User,
    tab: WorkspaceTab,
    text: str,
    day: date,
    provider: Provider,
    host: Host | None = None,
) -> RefineResult:
    """Change the tab's SQL to satisfy the viewer's line, or say why it cannot. Never raises.

    A tab with no version yet is built from the line (ask_sql). A tab with a version is refined: the model gets the
    current SQL, its base columns (one row run) and the tab's stored messages from before this line. Either way the
    model's SQL is checked and run as the viewer before it is kept. The viewer's line is stored before the model is
    asked; one Mongolian assistant line and, on success, the new version are stored at the end.

    Intended: when the saved SQL no longer passes for the viewer (base query refused), it returns a refusal with no
    model call, so the tab shows the refusal and no old rows. Any failure after the viewer's line is stored ends with
    one generic assistant line and no version. A tab closed meanwhile stores nothing and returns a refusal.
    """
    try:
        # Before this turn's line; failed exchanges left out (failed_turns_removed).
        history = failed_turns_removed([(message.role, message.text) for message in tab.messages.order_by("id")])
        current = tab.current()
        base_pk = current.pk if current is not None else None
        if not _store_line(tab, text):
            return RefineResult(status="refused", reason=TAB_GONE_REASON, version=None)
    except Exception as error:
        logger.warning("refine_tab: could not start (%s)", type(error).__name__)
        return RefineResult(status="refused", reason=ERROR_REASON, version=None)

    try:
        return _turn(user, tab, text, day, provider, host, current, base_pk, history)
    except Exception as error:
        logger.warning("refine_tab: failed after the line was stored (%s)", type(error).__name__)
        return _give_up(tab, text, base_pk)


def _turn(
    user: User,
    tab: WorkspaceTab,
    text: str,
    day: date,
    provider: Provider,
    host: Host | None,
    current: WorkspaceVersion | None,
    base_pk: int | None,
    history: list[tuple[str, str]],
) -> RefineResult:
    """The model work of refine_tab, after the viewer's line is stored. Its outcome is stored by _finish."""
    if not sqlanswer._setting_enabled():
        return _finish(tab, text, "off", OFF_REASON, "", base_pk, first_build=False)
    if not sqlanswer._database_ready():
        return _finish(tab, text, "unavailable", UNAVAILABLE_REASON, "", base_pk, first_build=False)

    governed: Host = host if host is not None else HrHost()
    catalogue = governed.catalogue_for(user)
    if not catalogue.views:
        return _finish(tab, text, "unavailable", NO_VIEWS_REASON, "", base_pk, first_build=False)
    catalogue_text = describe_text(catalogue) + known_values(governed, user, catalogue) + asker_line(user)

    if current is None:
        examples = examples_for(catalogue, text)
        status, reason, sql, labels, group, chart = _attempts(
            user,
            governed,
            lambda refusal: ask_sql_reply(provider, catalogue_text, text, day, refusal=refusal, examples=examples),
        )
        after = _total(user, sql, governed)[0] if status == "ok" else None
        return _finish(
            tab,
            text,
            status,
            reason,
            sql,
            base_pk,
            first_build=True,
            ok_line=refined_line(None, after),
            total=after,
            labels=labels,
            settings=_group_settings(group),
            chart=chart,
        )

    base = base_columns(user, current.sql, host=governed)
    if base.status == "refused":
        return _finish(tab, text, "refused", BASE_REASON, "", base_pk, first_build=False)
    if base.status != "ok":
        return _finish(tab, text, base.status, base.reason, "", base_pk, first_build=False)
    columns = base.columns
    current_group = spec_from_json(current.settings, columns).group_by
    status, reason, sql, labels, group, chart = _attempts(
        user,
        governed,
        lambda refusal: ask_refine_sql_reply(
            provider,
            catalogue_text,
            current.sql,
            columns,
            history,
            text,
            day,
            refusal=refusal,
            group=current_group,
            chart=current.chart,
        ),
        keep=current.chart,
        check=_null_filter_check(current.sql, text),
    )
    before = after = None
    if status == "ok":  # counted only for a refinement that worked: a refused one costs no extra run
        try:
            before = run_count(user, current.sql, columns, Spec(), host=governed)
        except Exception as error:
            logger.warning("workspace count failed (%s)", type(error).__name__)
        after = _total(user, sql, governed)[0]
        labels = _carried_labels(current.labels, labels)
    note = ""
    if status == "ok":
        shown = _filter_labels(user, governed, current.sql)
        note = dropped_note(current.sql, sql, before, after, shown)
        note += empty_lost_note(current.sql, sql, before, after, shown)
        note = _new_columns_note(user, governed, sql, columns, labels) + note
    return _finish(
        tab,
        text,
        status,
        reason,
        sql,
        base_pk,
        first_build=False,
        ok_line=refined_line(before, after) + note,
        total=after,
        labels=labels,
        settings=_group_settings(group),
        chart=chart,
    )


def _new_columns_note(user: User, governed: Host, sql: str, old: tuple[str, ...], labels: str) -> str:
    """column_note for the refined SQL's own columns (one row run). "" when they cannot be read. Never raises."""
    try:
        base = base_columns(user, sql, host=governed)
        return column_note(old, base.columns, labels) if base.status == "ok" else ""
    except Exception as error:
        logger.warning("workspace columns failed (%s)", type(error).__name__)
        return ""


def _filter_labels(user: User, governed: Host, sql: str) -> dict[str, str]:
    """Mongolian column labels (label_mn of the governed views the SQL names) for the plain-words dropped-filter note.
    {} when they cannot be found: the note then does not name the columns. Never raises."""
    try:
        return view_labels(governed.catalogue_for(user).views, sql)
    except Exception as error:
        logger.warning("workspace labels failed (%s)", type(error).__name__)
        return {}


def _group_settings(group: str) -> str:
    """The saved settings of a new version: the model's checked group column, or "" (no tool applied)."""
    return spec_to_json(Spec(group_by=group)) if group else ""
