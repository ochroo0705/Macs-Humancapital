"""The request-free read services of the workspace and saved tables (ws_pages.py). Database only: no gate, no host."""

from collections.abc import Callable

import pytest
from accounts.models import User

from assistant.models import (
    HelpQuestion,
    Outcome,
    SavedTable,
    VerifiedQuery,
    WorkspaceMessage,
    WorkspaceTab,
    WorkspaceVersion,
)
from assistant.ws_pages import chat_of, saved_head, saved_rows, workspace_view
from assistant.ws_suggest import AGE, STARTERS

PASSWORD = "x-long-pass-123"  # noqa: S105


@pytest.fixture
def people(db: None) -> dict[str, User]:
    return {name: User.objects.create_user(name, password=PASSWORD) for name in ("ann", "ben")}


def _tab(owner: User, title: str, source: HelpQuestion | None = None) -> WorkspaceTab:
    return WorkspaceTab.objects.create(owner=owner, title=title, source=source)


def _table(author: User | None, name: str, visibility: str = "shared") -> SavedTable:
    return SavedTable.objects.create(name=name, sql="SELECT 1 FROM t", author=author, visibility=visibility)


def test_workspace_view_newest_tab_and_none(people: dict[str, User]) -> None:
    ann = people["ann"]
    assert workspace_view(ann, None).current is None
    first = _tab(ann, "Эхний")
    second = _tab(ann, "Хоёр")

    view = workspace_view(ann, None)

    assert view.tabs == [first, second]
    assert view.current == second
    assert workspace_view(ann, first.pk).current == first


def test_workspace_view_does_not_create_a_tab(people: dict[str, User]) -> None:
    ann = people["ann"]

    workspace_view(ann, None)

    assert WorkspaceTab.objects.filter(owner=ann).count() == 0


def test_workspace_view_other_users_tab_raises(people: dict[str, User]) -> None:
    ann, ben = people["ann"], people["ben"]
    theirs = _tab(ben, "Бенийн")

    with pytest.raises(WorkspaceTab.DoesNotExist):
        workspace_view(ann, theirs.pk)


def test_chat_verify_offered_only_with_one_version_and_a_source(db: None, role_user: Callable[[str], User]) -> None:
    user = role_user("hr")
    question = HelpQuestion.objects.create(
        user=user, question="Хэлтсээр", outcome=Outcome.SQL, sql="SELECT 1 FROM GOV_EMPLOYEES"
    )
    tab = _tab(user, "Хэлтсээр", source=question)
    WorkspaceVersion.objects.create(tab=tab, question="Хэлтсээр", sql="SELECT 1 FROM GOV_EMPLOYEES")
    assert chat_of(tab).verify_id == question.pk

    WorkspaceVersion.objects.create(tab=tab, question="өөр", sql="SELECT 2 FROM GOV_EMPLOYEES")
    assert chat_of(tab).verify_id is None


def test_chat_verified_reflects_verified_query(db: None, role_user: Callable[[str], User]) -> None:
    user = role_user("hr")
    question = HelpQuestion.objects.create(
        user=user, question="Хэлтсээр", outcome=Outcome.SQL, sql="SELECT 1 FROM GOV_EMPLOYEES"
    )
    tab = _tab(user, "Хэлтсээр", source=question)
    WorkspaceVersion.objects.create(tab=tab, question="Хэлтсээр", sql="SELECT 1 FROM GOV_EMPLOYEES")
    assert chat_of(tab).verified is False

    VerifiedQuery.objects.create(question="q", sql="SELECT 1", views="", source=question, proposed_by=user)

    assert chat_of(tab).verified is True


def test_chat_can_undo_needs_two_versions(people: dict[str, User]) -> None:
    ann = people["ann"]
    tab = _tab(ann, "Хүснэгт")
    assert chat_of(tab).can_undo is False
    assert chat_of(tab).sql == ""

    WorkspaceVersion.objects.create(tab=tab, question="a", sql="SELECT 1")
    assert chat_of(tab).can_undo is False
    assert chat_of(tab).sql == "SELECT 1"

    WorkspaceVersion.objects.create(tab=tab, question="b", sql="SELECT 2")
    data = chat_of(tab)
    assert data.can_undo is True
    assert data.version_count == 2
    assert data.sql == "SELECT 2"


def test_chat_messages_oldest_first_as_role_and_text(people: dict[str, User]) -> None:
    ann = people["ann"]
    tab = _tab(ann, "Хүснэгт")
    WorkspaceMessage.objects.create(tab=tab, role="user", text="Сайн уу")
    WorkspaceMessage.objects.create(tab=tab, role="assistant", text="Сайн байна уу")

    assert chat_of(tab).messages == [("user", "Сайн уу"), ("assistant", "Сайн байна уу")]


def test_saved_rows_shared_and_own_private_only(people: dict[str, User]) -> None:
    ann, ben = people["ann"], people["ben"]
    ben.first_name, ben.last_name = "Бэн", "Бат"
    ben.save()
    _table(ben, "Ben shared")
    _table(ben, "Ben private", visibility="private")
    _table(ann, "Ann private", visibility="private")
    _table(None, "Orphan shared")

    rows = saved_rows(ann, "", "")

    assert [row.name for row in rows] == ["Ann private", "Ben shared", "Orphan shared"]
    ben_row = next(row for row in rows if row.name == "Ben shared")
    assert ben_row.author == "Бат Бэн"  # Django's get_full_name: last name first, as the list template shows it
    assert ben_row.visibility == "shared"
    assert ben_row.visibility_label == "Хамтын"
    assert ben_row.can_delete is False
    orphan = next(row for row in rows if row.name == "Orphan shared")
    assert orphan.author == ""
    own = next(row for row in rows if row.name == "Ann private")
    assert own.can_delete is True
    assert own.visibility_label == "Хувийн"


def test_saved_rows_filter_q_and_visibility(people: dict[str, User]) -> None:
    ann, ben = people["ann"], people["ben"]
    _table(ben, "Цалингийн жагсаалт")
    _table(ben, "Ажлын цаг", visibility="private")
    _table(ann, "Цалин private", visibility="private")

    assert [row.name for row in saved_rows(ann, "цалин", "")] == ["Цалин private", "Цалингийн жагсаалт"]
    assert [row.name for row in saved_rows(ann, "", "private")] == ["Цалин private"]
    assert [row.name for row in saved_rows(ann, "", "shared")] == ["Цалингийн жагсаалт"]
    assert [row.name for row in saved_rows(ann, "", "bogus")] == ["Цалин private", "Цалингийн жагсаалт"]
    # Ben's private table is never found, even by its name or by his username.
    assert [row.name for row in saved_rows(ann, "ажлын", "")] == []
    assert [row.name for row in saved_rows(ann, "ben", "")] == ["Цалингийн жагсаалт"]


def test_saved_rows_drops_nul_from_q(people: dict[str, User]) -> None:
    ann, ben = people["ann"], people["ben"]
    _table(ben, "Цалингийн жагсаалт")

    assert [row.name for row in saved_rows(ann, "цалин\x00", "")] == ["Цалингийн жагсаалт"]
    assert [row.name for row in saved_rows(ann, "\x00", "")] == ["Цалингийн жагсаалт"]


def test_saved_head_hides_other_users_private_table(people: dict[str, User]) -> None:
    ann, ben = people["ann"], people["ben"]
    shared = _table(ben, "Ben shared")
    private = _table(ben, "Ben private", visibility="private")

    assert saved_head(ann, shared.pk) == shared
    with pytest.raises(SavedTable.DoesNotExist):
        saved_head(ann, private.pk)
    with pytest.raises(SavedTable.DoesNotExist):
        saved_head(ann, 999_999)


def test_chat_of_carries_the_chips(people: dict[str, User]) -> None:
    ann = people["ann"]
    tab = _tab(ann, "Хүснэгт")
    assert chat_of(tab).chips == list(STARTERS)  # an empty tab gets the starter questions

    WorkspaceVersion.objects.create(tab=tab, question="a", sql="SELECT A, BIRTH_DATE FROM GOV_EMPLOYEES")
    assert chat_of(tab).chips == [AGE]
