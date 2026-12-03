"""The request-free read services of the workspace and the saved tables: the data half of the workspace page, the chat
pane and the saved list. The Django views in ws_views.py and saved_views.py call these and add the HTML, the links and
the messages; the React pages call the JSON endpoints that wrap them.

Nothing here touches a request, a session or a template. Owners and visibility are checked here, so a caller cannot
forget them: a tab that is not the viewer's raises `WorkspaceTab.DoesNotExist`, and a saved table outside
`saved_tables.visible_to` raises `SavedTable.DoesNotExist`. Views turn both into 404.
`workspace_view` never creates a tab: the zero-tab redirect that makes the first tab stays in the Django view.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from accounts.models import User

from assistant.models import SavedTable, VerifiedQuery, WorkspaceTab
from assistant.saved_tables import can_delete, filter_tables, visible_to
from assistant.ws_service import tabs_of
from assistant.ws_suggest import chips_of


@dataclass(frozen=True)
class WorkspaceView:
    """The tab strip and the tab on show. `current` is None when the viewer has no tab (pk None) or the newest one."""

    tabs: list[WorkspaceTab]
    current: WorkspaceTab | None


def workspace_view(user: User, pk: int | None) -> WorkspaceView:
    """The viewer's tabs, and the tab to show: the one with `pk`, or the newest when `pk` is None. Never creates a tab.
    Raises `WorkspaceTab.DoesNotExist` when `pk` is not one of the viewer's tabs."""
    tabs = tabs_of(user)
    if pk is None:
        return WorkspaceView(tabs=tabs, current=tabs[-1] if tabs else None)
    return WorkspaceView(tabs=tabs, current=WorkspaceTab.objects.get(pk=pk, owner=user))


@dataclass(frozen=True)
class ChatData:
    """What the chat pane shows about a tab: the stored lines oldest first as (role, text), the current version's SQL,
    the number of versions, whether undo is offered, the source answer's verify state and the follow-up chips as
    (label, text) pairs (ws_suggest.chips_of)."""

    messages: list[tuple[str, str]]
    sql: str
    version_count: int
    can_undo: bool
    verify_id: int | None
    verified: bool
    chips: list[tuple[str, str]]


def chat_of(tab: WorkspaceTab) -> ChatData:
    """The chat data of a tab. «Зөв гэж тэмдэглэх» belongs to the answer the tab was opened from, so it is offered only
    while the table is still that answer (one version): after a refinement the stored question no longer matches."""
    version = tab.current()
    version_count = tab.versions.count()
    verify_id = tab.source_id if tab.source_id and version_count == 1 else None
    return ChatData(
        messages=[(message.role, message.text) for message in tab.messages.order_by("id")],
        sql=version.sql if version is not None else "",
        version_count=version_count,
        can_undo=version_count > 1,
        verify_id=verify_id,
        verified=bool(verify_id) and VerifiedQuery.objects.filter(source_id=verify_id).exists(),
        chips=chips_of(version),
    )


@dataclass(frozen=True)
class SavedRow:
    """One line of the saved list. `author` is the author's full name, else the username, else "" (deleted author)."""

    id: int
    name: str
    visibility: str
    visibility_label: str
    author: str
    updated: datetime  # the table's updated_at
    can_delete: bool


def _author_name(table: SavedTable) -> str:
    if table.author is None:
        return ""
    return table.author.get_full_name() or table.author.get_username()


def saved_rows(user: User, q: str, visibility: str) -> list[SavedRow]:
    """The saved tables the viewer may see, by name, narrowed by `q` and `visibility` (see saved_tables.filter_tables).
    An unknown visibility means all. A NUL character in `q` is dropped and the rest is stripped: PostgreSQL refuses a
    NUL inside a text comparison, so it would be a 500 rather than an empty list."""
    q = q.replace("\x00", "").strip()
    tables = filter_tables(visible_to(user), q, visibility).select_related("author")
    return [
        SavedRow(
            id=table.pk,
            name=table.name,
            visibility=table.visibility,
            visibility_label=table.get_visibility_display(),
            author=_author_name(table),
            updated=table.updated_at,
            can_delete=can_delete(user, table),
        )
        for table in tables
    ]


def saved_head(user: User, pk: int) -> SavedTable:
    """One saved table the viewer may see. Raises `SavedTable.DoesNotExist` for a table that is not visible to them,
    the same answer as for an id that does not exist."""
    return visible_to(user).get(pk=pk)
