"""Mongolian column labels of the workspace table: the pure rules (ws_labels.py) and the label text the table pane and
the copy text use (ws_pane.py, ws_text.py). No Firebird: the fake host and the gate fixtures of ws_table_fixtures.py."""

# ruff: noqa: F811  (the imported fixtures are named again as test arguments)

from sqlcore.catalogue import Column, View

from assistant.tests.ws_table_fixtures import (  # noqa: F401  (fixtures)
    FakeHost,
    _clear_gate_cache,
    _tab,
    gate,
    host,
)
from assistant.ws_labels import display_names, view_labels

PEOPLE = View(
    name="GOV_EMPLOYEES",
    description="Employees",
    columns=(
        Column("ID", "employee id", label_mn="Ажилтны дугаар"),
        Column("NAME", "full name", label_mn="Нэр"),
        Column("BIRTH_DATE", "birth date", label_mn="Төрсөн огноо"),
        Column("STATE", "state", label_mn="Төлөв"),
        Column("NOTE", "no label here"),
    ),
)
CHILDREN = View(
    name="GOV_CHILDREN",
    description="Children",
    columns=(
        Column("ID", "employee id", label_mn="Ажилтны дугаар"),
        Column("BIRTH_DATE", "child's birth date", label_mn="Хүүхдийн төрсөн огноо"),
        Column("STATUS", "status", label_mn="Төлөв"),
    ),
)


def test_labels_come_only_from_views_the_sql_names() -> None:
    labels = view_labels((PEOPLE, CHILDREN), "select id, birth_date from gov_employees")

    assert labels == {"ID": "Ажилтны дугаар", "NAME": "Нэр", "BIRTH_DATE": "Төрсөн огноо", "STATE": "Төлөв"}


def test_a_view_name_inside_a_longer_word_does_not_count() -> None:
    assert view_labels((PEOPLE,), "SELECT ID FROM GOV_EMPLOYEES_OLD") == {}


def test_views_that_disagree_give_no_label_and_views_that_agree_do() -> None:
    labels = view_labels((PEOPLE, CHILDREN), "SELECT * FROM GOV_EMPLOYEES e JOIN GOV_CHILDREN c ON c.ID = e.ID")

    assert "BIRTH_DATE" not in labels  # «Төрсөн огноо» or «Хүүхдийн төрсөн огноо»: not known, so the name stays
    assert labels["ID"] == "Ажилтны дугаар"  # both views say the same


def test_display_names_keep_the_name_without_a_label_and_for_an_alias() -> None:
    names = display_names(("ID", "Note", "CNT"), {"ID": "Ажилтны дугаар"})

    assert names == {"ID": "Ажилтны дугаар", "NOTE": "Note", "CNT": "CNT"}


def test_two_columns_with_one_label_both_show_their_names() -> None:
    names = display_names(("STATE", "STATUS", "NAME"), {"STATE": "Төлөв", "STATUS": "Төлөв", "NAME": "Нэр"})

    assert names == {"STATE": "STATE", "STATUS": "STATUS", "NAME": "Нэр"}


def test_every_governed_column_has_a_short_label() -> None:
    """The real description files: a column without label_mn would show its database name on the page."""
    from hr_sql.descriptions import load_all

    missing = [
        f"{view.name}.{column.name}"
        for view in load_all().values()
        for column in view.columns
        if not column.label_mn or len(column.label_mn) > 30
    ]

    assert missing == []
