"""The write rules of the workspace, request-free: make a tab, open one from a governed SQL answer, rename, close,
ask the model for a change, undo, save a tab as a saved table and delete a saved table.

Each function returns an outcome (a status code plus the Mongolian line the viewer sees) and never touches a request,
a message, a redirect or a template. The Django views in ws_views.py and saved_views.py and the API routes in
app/api/assistant_workspace.py call these and add their own answer. Owners are checked by the caller (the view or the
route fetches the tab with owner=user), as in ws_service.

The viewer's text is cleaned with clean_text first: a NUL character is never stored (PostgreSQL refuses it in a text
column), then the ends are stripped.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from accounts.models import User

from assistant import ws_run, ws_text
from assistant.models import HelpQuestion, SavedTable, WorkspaceTab
from assistant.providers import Provider, get_provider
from assistant.saved_tables import can_delete
from assistant.ws_query import TableQuery, effective_spec
from assistant.ws_service import (
    PROVIDER_LINE,
    TAB_GONE_REASON,
    RefineResult,
    WorkspaceLimit,
    close,
    new_tab,
    note_undo,
    open_from_question,
    refine_tab,
    rename,
    tabs_of,
    undo,
)
from assistant.ws_sql import spec_to_json, usable_columns

EMPTY_TITLE_TEXT = "Хүснэгтийн гарчгийг бичнэ үү."  # the message when a rename is sent with no title
CHAT_MAX_CHARS = 500  # a chat line longer than this (after stripping) is refused
CHAT_EMPTY_TEXT = "Асуултаа бичнэ үү."
CHAT_TOO_LONG_TEXT = f"Асуулт {CHAT_MAX_CHARS} тэмдэгтээс урт байна."
SAVE_NAME_TEXT = "Нэр оруулна уу."  # a saved table needs a name of 1 to 80 characters
SAVE_EMPTY_TEXT = "Хүснэгт хоосон байна."  # the tab has no SQL yet, so there is nothing to save
SAVED_TEXT = "Тайланд хадгаллаа."
SAVE_NAME_MAX = 80
SAVE_VISIBILITIES = ("shared", "private")
DELETED_TEXT = "Устгалаа."  # the line after a saved table is deleted

CODE_NOT_FOUND = "not_found"
CODE_FORBIDDEN = "forbidden"
CODE_LIMIT = "limit"
CODE_PROVIDER_OFF = "provider_off"
CODE_BAD_INPUT = "bad_input"

ProviderOf = Callable[[], Provider | None]
Refine = Callable[..., RefineResult]


@dataclass(frozen=True)
class Outcome:
    """The result of one write. `text` is the Mongolian line for the viewer ("" when there is none); `code` is one of
    "", "not_found", "forbidden", "limit", "provider_off", "bad_input"."""

    ok: bool
    text: str = ""
    code: str = ""


@dataclass(frozen=True)
class AskOutcome:
    """The result of one chat line. A refinement that the guard or the model refused is ok with the stored assistant
    line in the chat; `table_changed` says a new version was saved, `title_changed` that the title changed,
    `zero_rows` that the new version has no rows at all."""

    ok: bool
    text: str
    code: str
    table_changed: bool
    title_changed: bool
    zero_rows: bool


def clean_text(raw: str) -> str:
    """The viewer's text with NUL characters dropped and the ends stripped."""
    return raw.replace("\x00", "").strip()


def _tab_title(tab: WorkspaceTab) -> str | None:
    """The tab's title as the database has it now (a first question renames the tab in another row write); None when
    the tab is gone."""
    return WorkspaceTab.objects.filter(pk=tab.pk).values_list("title", flat=True).first()


def new(user: User) -> tuple[WorkspaceTab | None, Outcome]:
    """Make an empty tab. Past the tab limit: no tab, and the limit line."""
    try:
        return new_tab(user), Outcome(True)
    except WorkspaceLimit as exc:
        return None, Outcome(False, str(exc), CODE_LIMIT)


def open_question(user: User, question_id: int) -> tuple[WorkspaceTab | None, Outcome]:
    """The tab made from one of the viewer's governed SQL answers (made on the first call, reused after). Someone
    else's question, a question that is not SQL, or whose SQL no longer passes the checker: not found."""
    question = HelpQuestion.objects.filter(pk=question_id, user=user).first()
    if question is None:
        return None, Outcome(False, "", CODE_NOT_FOUND)
    try:
        tab = open_from_question(user, question)
    except PermissionError:
        return None, Outcome(False, "", CODE_NOT_FOUND)
    except WorkspaceLimit as exc:
        return None, Outcome(False, str(exc), CODE_LIMIT)
    return tab, Outcome(True)


def rename_tab(tab: WorkspaceTab, title: str) -> Outcome:
    """Change the tab's title. A blank title (after cleaning) is refused and nothing changes; the title is cut to 80."""
    cleaned = clean_text(title)
    if not cleaned:
        return Outcome(False, EMPTY_TITLE_TEXT, CODE_BAD_INPUT)
    rename(tab, cleaned)
    return Outcome(True)


def close_tab(tab: WorkspaceTab) -> Outcome:
    """Delete the tab with its versions and messages. The line names the tab's title as it was."""
    title = tab.title
    close(tab)
    return Outcome(True, f"«{title}» хүснэгт хаагдлаа.")


def next_tab_after_close(user: User, closed_pk: int, current: int | None) -> int | None:
    """The tab a close opens next, as the Django redirect does: `current` when it is another tab of the viewer, else
    the newest remaining tab, else None. Call after the tab is closed, so the closed tab is never the answer."""
    if current is not None and current != closed_pk and WorkspaceTab.objects.filter(pk=current, owner=user).exists():
        return current
    tabs = tabs_of(user)
    return tabs[-1].pk if tabs else None


def ask(
    user: User,
    tab: WorkspaceTab,
    text: str,
    today: date,
    provider_of: ProviderOf = get_provider,
    refine: Refine = refine_tab,
) -> AskOutcome:
    """One line from the viewer: the tab's SQL is refined (or built, for an empty tab) by refine_tab, the governed path.
    It is called here outside any transaction.atomic block, because it locks the tab and asks the model.

    `provider_of` and `refine` are seams: production uses the defaults; the Django view passes its own module names so
    the tests can replace them there. A tab closed meanwhile answers not_found.
    """
    line = clean_text(text)
    if not line:
        return AskOutcome(False, CHAT_EMPTY_TEXT, CODE_BAD_INPUT, False, False, False)
    if len(line) > CHAT_MAX_CHARS:
        return AskOutcome(False, CHAT_TOO_LONG_TEXT, CODE_BAD_INPUT, False, False, False)
    provider = provider_of()
    if provider is None:
        return AskOutcome(False, PROVIDER_LINE, CODE_PROVIDER_OFF, False, False, False)
    title_before = _tab_title(tab)
    result = refine(user, tab, line, today, provider)
    if result.reason == TAB_GONE_REASON:
        return AskOutcome(False, "", CODE_NOT_FOUND, False, False, False)
    saved = result.version is not None
    title_after = _tab_title(tab)
    title_changed = title_after is not None and title_after != title_before
    return AskOutcome(True, "", "", saved, title_changed, saved and result.total == 0)


def undo_tab(user: User, tab: WorkspaceTab) -> bool:
    """Go back one version. True when a version was removed (then the undo line is stored); a tab with one version
    has nothing to go back to and stores nothing."""
    current = tab.current()
    before_pk = current.pk if current is not None else None
    after = undo(tab)
    removed = after is not None and after.pk != before_pk
    if after is not None and removed:
        note_undo(user, tab, after)
    return removed


def save_table(
    user: User, tab: WorkspaceTab, name: str, visibility: str, query: TableQuery
) -> tuple[SavedTable | None, Outcome]:
    """Save the tab's current SQL and labels as a saved table, with the table settings from `query` (the address of the
    pane). An empty tab, a bad name or a base run that is not ok saves nothing and says why. An unknown visibility is
    shared."""
    version = tab.current()
    if version is None:
        return None, Outcome(False, SAVE_EMPTY_TEXT, CODE_BAD_INPUT)
    cleaned = clean_text(name)
    if not 1 <= len(cleaned) <= SAVE_NAME_MAX:
        return None, Outcome(False, SAVE_NAME_TEXT, CODE_BAD_INPUT)
    if visibility not in SAVE_VISIBILITIES:
        visibility = "shared"
    base = ws_run.base_columns(user, version.sql)
    if base.status != "ok":
        return None, Outcome(False, ws_text.reason_line(base.status, base.reason), CODE_BAD_INPUT)
    spec = effective_spec(query, version.settings, base.columns, usable_columns(base.columns))
    table = SavedTable.objects.create(
        name=cleaned,
        sql=version.sql,
        labels=version.labels,
        settings=spec_to_json(spec),
        author=user,
        visibility=visibility,
    )
    return table, Outcome(True, SAVED_TEXT)


def delete_saved(user: User, table: SavedTable) -> Outcome:
    """Delete a saved table. Only its author, or a user who may manage saved tables, may: otherwise forbidden."""
    if not can_delete(user, table):
        return Outcome(False, "", CODE_FORBIDDEN)
    table.delete()
    return Outcome(True, DELETED_TEXT)
