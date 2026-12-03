"""The request-free write rules of the workspace (ws_actions.py): new, open from a question, rename, close, ask, undo,
save and delete a saved table. No request, no client: the Django views and the API routes both call these.

The database is real. The model is not: `refine` is passed in as a fake (the default is ws_service.refine_tab), and
the provider is a sentinel object or None. The base run of a save is replaced in ws_run.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from accounts.models import User

from assistant import ws_actions, ws_run, ws_service, ws_text
from assistant.models import HelpQuestion, Outcome, SavedTable, WorkspaceTab
from assistant.ws_actions import (
    CHAT_EMPTY_TEXT,
    CHAT_MAX_CHARS,
    CHAT_TOO_LONG_TEXT,
    EMPTY_TITLE_TEXT,
    SAVE_EMPTY_TEXT,
    SAVE_NAME_MAX,
    SAVE_NAME_TEXT,
    SAVED_TEXT,
)
from assistant.ws_limits import MAX_TABS
from assistant.ws_query import TableQuery
from assistant.ws_service import PROVIDER_LINE, TITLE_MAX, RefineResult

TODAY = date(2026, 11, 30)
SQL = "SELECT ID, NAME FROM GOV_EMPLOYEES"
NEW_SQL = "SELECT ID, NAME, DEPT FROM GOV_EMPLOYEES"


def _user(name: str, superuser: bool = False) -> User:
    if superuser:
        return User.objects.create_superuser(name, password="x")  # type: ignore[attr-defined] # noqa: S106
    return User.objects.create_user(name, password="x")  # type: ignore[attr-defined] # noqa: S106


def _refuse(*args: Any, **kwargs: Any) -> RefineResult:
    raise AssertionError("refine must not be called here")


def _tab_with_version(user: User, title: str = "Хүснэгт") -> WorkspaceTab:
    tab = ws_service.new_tab(user, title)
    ws_service.add_version(tab, "question", SQL, settings="", labels="")
    return tab


def _no_refine_provider() -> object:
    return object()


# --- new, open_question ---------------------------------------------------------------------------------------


def test_new_at_the_limit_returns_limit_outcome_and_no_tab(db: None) -> None:
    user = _user("ws_act_limit")
    for _ in range(MAX_TABS):
        ws_service.new_tab(user)

    tab, outcome = ws_actions.new(user)

    assert tab is None
    assert outcome.ok is False
    assert outcome.code == "limit"
    assert outcome.text == f"Нээлттэй хүснэгт {MAX_TABS} байна. Нэгийг хаагаад дахин оролдоно уу."
    assert WorkspaceTab.objects.filter(owner=user).count() == MAX_TABS


def test_new_creates_a_tab_and_is_ok(db: None) -> None:
    user = _user("ws_act_new")

    tab, outcome = ws_actions.new(user)

    assert tab is not None and tab.owner_id == user.pk
    assert outcome == ws_actions.Outcome(True)


def test_open_question_of_another_user_is_not_found(db: None) -> None:
    owner = _user("ws_act_owner")
    other = _user("ws_act_other")
    question = HelpQuestion.objects.create(user=owner, question="Нийт", outcome=Outcome.SQL, sql=SQL, sql_labels="")

    tab, outcome = ws_actions.open_question(other, question.pk)

    assert tab is None
    assert outcome.ok is False and outcome.code == "not_found"
    assert not WorkspaceTab.objects.filter(owner=other).exists()


def test_open_question_missing_id_is_not_found(db: None) -> None:
    user = _user("ws_act_missing")

    tab, outcome = ws_actions.open_question(user, 987654)

    assert tab is None and outcome.code == "not_found"


def test_open_question_past_the_limit_is_limit(db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    user = _user("ws_act_open_limit")
    # The checker would need a Firebird catalogue for this viewer; the limit check comes after it, so it is passed.
    monkeypatch.setattr(ws_service, "catalogue_for", lambda viewer: None)
    monkeypatch.setattr(ws_service, "check_sql", lambda sql, catalogue: SimpleNamespace(sql=sql))
    question = HelpQuestion.objects.create(user=user, question="Нийт", outcome=Outcome.SQL, sql=SQL, sql_labels="")
    for _ in range(MAX_TABS):
        ws_service.new_tab(user)

    tab, outcome = ws_actions.open_question(user, question.pk)

    assert tab is None and outcome.code == "limit"


# --- rename, close --------------------------------------------------------------------------------------------


def test_rename_blank_is_refused_and_title_unchanged(db: None) -> None:
    user = _user("ws_act_blank")
    tab = _tab_with_version(user, "Анхны")

    for blank in ("", "   ", "\x00", " \x00 "):
        outcome = ws_actions.rename_tab(tab, blank)
        assert outcome == ws_actions.Outcome(False, EMPTY_TITLE_TEXT, "bad_input")

    assert WorkspaceTab.objects.get(pk=tab.pk).title == "Анхны"


def test_rename_cuts_to_title_max(db: None) -> None:
    user = _user("ws_act_cut")
    tab = _tab_with_version(user)

    outcome = ws_actions.rename_tab(tab, "а" * (TITLE_MAX + 1))

    assert outcome.ok is True
    assert WorkspaceTab.objects.get(pk=tab.pk).title == "а" * TITLE_MAX


def test_rename_strips_the_title(db: None) -> None:
    user = _user("ws_act_strip")
    tab = _tab_with_version(user)

    ws_actions.rename_tab(tab, "  Шинэ нэр  ")

    assert WorkspaceTab.objects.get(pk=tab.pk).title == "Шинэ нэр"


def test_close_text_names_the_title(db: None) -> None:
    user = _user("ws_act_close")
    tab = _tab_with_version(user, "Ажилтнууд")

    outcome = ws_actions.close_tab(tab)

    assert outcome == ws_actions.Outcome(True, "«Ажилтнууд» хүснэгт хаагдлаа.")
    assert not WorkspaceTab.objects.filter(pk=tab.pk).exists()


def test_next_tab_after_close_keeps_current_when_it_is_another_tab_of_the_viewer(db: None) -> None:
    user = _user("ws_act_next_keep")
    older = ws_service.new_tab(user, "Хуучин")
    newer = ws_service.new_tab(user, "Шинэ")

    assert ws_actions.next_tab_after_close(user, older.pk, newer.pk) == newer.pk


def test_next_tab_after_close_falls_back_to_newest_remaining(db: None) -> None:
    user = _user("ws_act_next_newest")
    older = ws_service.new_tab(user, "Хуучин")
    newer = ws_service.new_tab(user, "Шинэ")

    assert ws_actions.next_tab_after_close(user, older.pk, None) == newer.pk  # no current
    assert ws_actions.next_tab_after_close(user, older.pk, older.pk) == newer.pk  # current is the closed tab
    newer.delete()  # the caller closes the tab before it asks, so the closed tab is never the answer
    assert ws_actions.next_tab_after_close(user, newer.pk, newer.pk) == older.pk
    older.delete()
    assert ws_actions.next_tab_after_close(user, older.pk, None) is None  # nothing remains


def test_next_tab_after_close_never_returns_another_viewers_tab(db: None) -> None:
    user = _user("ws_act_next_foreign")
    other = _user("ws_act_next_foreign_other")
    mine = ws_service.new_tab(user, "Миний")
    foreign = ws_service.new_tab(other, "Бусдын")

    assert ws_actions.next_tab_after_close(user, 0, foreign.pk) == mine.pk
    assert ws_actions.next_tab_after_close(other, 0, mine.pk) == foreign.pk


# --- ask ------------------------------------------------------------------------------------------------------


def test_ask_empty_and_too_long_and_no_provider(db: None) -> None:
    user = _user("ws_act_ask_bad")
    tab = _tab_with_version(user)

    empty = ws_actions.ask(user, tab, "   ", TODAY, provider_of=_no_refine_provider, refine=_refuse)
    too_long = ws_actions.ask(
        user, tab, "а" * (CHAT_MAX_CHARS + 1), TODAY, provider_of=_no_refine_provider, refine=_refuse
    )
    off = ws_actions.ask(user, tab, "Хэлтсийг нэм", TODAY, provider_of=lambda: None, refine=_refuse)

    assert empty.ok is False and empty.text == CHAT_EMPTY_TEXT and empty.code == "bad_input"
    assert too_long.ok is False and too_long.text == CHAT_TOO_LONG_TEXT and too_long.code == "bad_input"
    assert off.ok is False and off.text == PROVIDER_LINE and off.code == "provider_off"
    assert not WorkspaceTab.objects.get(pk=tab.pk).messages.exists()


def test_ask_accepts_exactly_the_max_length_after_strip(db: None) -> None:
    user = _user("ws_act_ask_max")
    tab = _tab_with_version(user)
    seen: list[str] = []

    def refine(_user: Any, _tab: Any, text: str, *args: Any) -> RefineResult:
        seen.append(text)
        return RefineResult(status="refused", reason="", version=None)

    outcome = ws_actions.ask(
        user, tab, "  " + "а" * CHAT_MAX_CHARS + "  ", TODAY, provider_of=_no_refine_provider, refine=refine
    )

    assert outcome.ok is True
    assert seen == ["а" * CHAT_MAX_CHARS]


def test_ask_ok_sets_table_changed_and_zero_rows_only_for_total_zero(db: None) -> None:
    user = _user("ws_act_ask_ok")
    tab = _tab_with_version(user)
    version = ws_service.add_version(tab, "q2", NEW_SQL)

    def refine_with(total: int | None) -> Any:
        def refine(*args: Any, **kwargs: Any) -> RefineResult:
            return RefineResult(status="ok", reason="", version=version, total=total)

        return refine

    counted = ws_actions.ask(user, tab, "Хэлтсийг нэм", TODAY, provider_of=_no_refine_provider, refine=refine_with(3))
    empty = ws_actions.ask(user, tab, "Хэлтсийг нэм", TODAY, provider_of=_no_refine_provider, refine=refine_with(0))
    not_counted = ws_actions.ask(
        user, tab, "Хэлтсийг нэм", TODAY, provider_of=_no_refine_provider, refine=refine_with(None)
    )

    assert counted == ws_actions.AskOutcome(True, "", "", True, False, False)
    assert empty.table_changed is True and empty.zero_rows is True
    assert not_counted.table_changed is True and not_counted.zero_rows is False


def test_ask_refused_by_the_guard_changes_nothing_and_is_ok(db: None) -> None:
    user = _user("ws_act_ask_refused")
    tab = _tab_with_version(user)

    def refine(*args: Any, **kwargs: Any) -> RefineResult:
        return RefineResult(status="refused", reason="x", version=None)

    outcome = ws_actions.ask(user, tab, "Нийт", TODAY, provider_of=_no_refine_provider, refine=refine)

    assert outcome == ws_actions.AskOutcome(True, "", "", False, False, False)


def test_ask_title_changed_when_the_first_question_renames(db: None) -> None:
    user = _user("ws_act_ask_title")
    tab = ws_service.new_tab(user)  # the default title, no version yet
    version = ws_service.add_version(tab, "q", SQL)

    def refine(*args: Any, **kwargs: Any) -> RefineResult:
        WorkspaceTab.objects.filter(pk=tab.pk).update(title="Нийт ажилтан")
        return RefineResult(status="ok", reason="", version=version, total=2)

    outcome = ws_actions.ask(user, tab, "Нийт ажилтан", TODAY, provider_of=_no_refine_provider, refine=refine)

    assert outcome.title_changed is True
    assert outcome.table_changed is True


def test_ask_on_a_tab_closed_meanwhile_does_not_raise(db: None) -> None:
    user = _user("ws_act_ask_gone")
    tab = _tab_with_version(user)
    WorkspaceTab.objects.filter(pk=tab.pk).delete()

    outcome = ws_actions.ask(user, tab, "Нийт", TODAY, provider_of=_no_refine_provider)

    assert outcome.ok is False
    assert outcome.code == "not_found"
    assert outcome.table_changed is False and outcome.title_changed is False


# --- undo -----------------------------------------------------------------------------------------------------


def test_undo_one_version_returns_false_and_stores_no_line(db: None) -> None:
    user = _user("ws_act_undo_one")
    tab = _tab_with_version(user)

    removed = ws_actions.undo_tab(user, tab)

    assert removed is False
    assert not tab.messages.exists()


def test_undo_two_versions_returns_true_and_stores_one_line(db: None) -> None:
    user = _user("ws_act_undo_two")
    tab = _tab_with_version(user)
    ws_service.add_version(tab, "q2", NEW_SQL)

    removed = ws_actions.undo_tab(user, tab)

    assert removed is True
    assert tab.versions.count() == 1
    assert tab.messages.count() == 1
    assert tab.messages.get().role == "assistant"


# --- save_table -----------------------------------------------------------------------------------------------


def _base(status: str = "ok", reason: str = "", columns: tuple[str, ...] = ("ID", "NAME")) -> SimpleNamespace:
    return SimpleNamespace(status=status, reason=reason, columns=columns)


def test_save_empty_tab_name_bounds_and_unknown_visibility_becomes_shared(
    db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _user("ws_act_save")
    monkeypatch.setattr(ws_run, "base_columns", lambda user, sql: _base())
    empty_tab = ws_service.new_tab(user)
    tab = _tab_with_version(user)

    table, outcome = ws_actions.save_table(user, empty_tab, "Имя", "shared", TableQuery())
    assert table is None and outcome == ws_actions.Outcome(False, SAVE_EMPTY_TEXT, "bad_input")

    for bad_name in ("", "   ", "\x00", "а" * (SAVE_NAME_MAX + 1)):
        table, outcome = ws_actions.save_table(user, tab, bad_name, "shared", TableQuery())
        assert table is None
        assert outcome == ws_actions.Outcome(False, SAVE_NAME_TEXT, "bad_input")
    assert not SavedTable.objects.filter(author=user).exists()

    table, outcome = ws_actions.save_table(user, tab, "а" * SAVE_NAME_MAX, "admin", TableQuery())
    assert outcome == ws_actions.Outcome(True, SAVED_TEXT)
    assert table is not None
    assert table.visibility == "shared"
    assert table.author_id == user.pk
    assert table.sql == SQL


def test_save_private_visibility_is_kept(db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    user = _user("ws_act_save_private")
    monkeypatch.setattr(ws_run, "base_columns", lambda user, sql: _base())
    tab = _tab_with_version(user)

    table, _ = ws_actions.save_table(user, tab, "Хувийн", "private", TableQuery())

    assert table is not None and table.visibility == "private"


def test_save_refused_base_gives_the_reason_line_and_creates_nothing(db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    user = _user("ws_act_save_base")
    monkeypatch.setattr(ws_run, "base_columns", lambda user, sql: _base("refused", "English reason"))
    tab = _tab_with_version(user)

    table, outcome = ws_actions.save_table(user, tab, "Нэр", "shared", TableQuery())

    assert table is None
    assert outcome == ws_actions.Outcome(False, ws_text.reason_line("refused", "English reason"), "bad_input")
    assert not SavedTable.objects.exists()


# --- delete_saved ---------------------------------------------------------------------------------------------


def _saved(author: User) -> SavedTable:
    return SavedTable.objects.create(name="Нэр", sql=SQL, labels="", settings="", author=author, visibility="shared")


def test_delete_saved_needs_author_or_manage_right(db: None) -> None:
    author = _user("ws_act_author")
    other = _user("ws_act_stranger")
    manager = _user("ws_act_manager", superuser=True)
    table = _saved(author)

    refused = ws_actions.delete_saved(other, table)
    assert refused == ws_actions.Outcome(False, "", "forbidden")
    assert SavedTable.objects.filter(pk=table.pk).exists()

    by_manager = ws_actions.delete_saved(manager, table)
    assert by_manager == ws_actions.Outcome(True, "Устгалаа.")
    assert not SavedTable.objects.filter(pk=table.pk).exists()

    table2 = _saved(author)
    by_author = ws_actions.delete_saved(author, table2)
    assert by_author.ok is True
    assert not SavedTable.objects.filter(pk=table2.pk).exists()
