"""The text of the workspace table: the Mongolian reason lines, the operator words, the number and cell text, and
the column names the page shows (the model's headings, the reviewed view labels). Pure functions with no request, no
database and no page: ws_views.py calls them and keeps the old private names as aliases.

`views_of` is a callable that gives the governed views a viewer may read (ws_views passes its own catalogue seam, so
the tests can replace it without Firebird).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Any

from accounts.models import User

from assistant import sqlanswer
from assistant.ws_labels import display_names, view_labels
from assistant.ws_sql import Filter

logger = logging.getLogger(__name__)

# The table pane (ws_table). ws_run's reasons are English and may echo viewer text, so the page shows these instead.
TABLE_REASONS = {
    "off": "Энэ хүснэгт одоо харагдахгүй байна.",
    "unavailable": "Өгөгдлийн сан бэлэн биш байна. Дараа дахин оролдоно уу.",
    "no_views": "Танд асуух өгөгдлийн хүснэгт алга.",
    "refused": "Энэ хүснэгтийг одоо харуулах боломжгүй байна. Шүүлтүүрээ арилгаад үзнэ үү.",
}
OP_LABELS = {
    "contains": "агуулсан",
    "eq": "тэнцүү",
    "gt": "их",
    "lt": "бага",
    "empty": "хоосон",
    "notempty": "хоосон биш",
}
SHOWN_DECIMALS = 2  # a computed number (an age, an average) shows at most this many decimals
EMPTY_TAB_TEXT = "Хүснэгт хараахан хоосон байна. Чатаар асуулт асууж хүснэгтээ бөглөнө үү."  # a tab with no version yet


def model_labels_of(text: str) -> dict[str, str]:
    """The headings the model gave for a version's columns (WorkspaceVersion.labels, JSON text), upper-case name ->
    heading. Anything that is not a JSON object of text values gives {}; never raises."""
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {key.upper(): value for key, value in data.items() if isinstance(key, str) and isinstance(value, str)}


def names_of(
    views_of: Callable[[User], tuple],
    user: User,
    sql: str,
    columns: tuple[str, ...],
    model_labels: str = "",
) -> dict[str, str]:
    """Upper-case column name -> the text the page shows for it: the Mongolian label of a governed view column, else
    the heading the model gave for the version (model_labels), else the column name (ws_labels). A reviewed view label
    wins over the model's. Display only; addresses and form values keep the column name. A failure here never
    breaks the table: the names are shown instead."""
    try:
        labels = {**model_labels_of(model_labels), **view_labels(views_of(user), sql)}
        return display_names(columns, labels)
    except Exception as exc:
        logger.warning("workspace labels failed: %s", type(exc).__name__)
        return {name.upper(): name for name in columns}


def condition_names_of(
    views_of: Callable[[User], tuple],
    user: User,
    sql: str,
    model_labels: str = "",
) -> dict[str, str]:
    """Upper-case column name -> label for every column of the governed views the SQL names, not only the result's own
    columns: a condition can be about a column the table does not show. The model's headings fill the gaps. {} on a
    failure (the conditions then show column names)."""
    try:
        return {**model_labels_of(model_labels), **view_labels(views_of(user), sql)}
    except Exception as exc:
        logger.warning("workspace condition labels failed: %s", type(exc).__name__)
        return {}


def shown(names: dict[str, str], column: str) -> str:
    """The text shown for a column: its label when it has one, else the name as given."""
    return names.get(column.upper(), column)


def filter_label(item: Filter, names: dict[str, str]) -> str:
    """One filter in words, as the chip shows it: «столбец нөхцөл «утга»»."""
    return f"{shown(names, item.column)} {OP_LABELS.get(item.op, item.op)}" + (
        "" if item.op in ("empty", "notempty") else f" «{item.value}»"
    )


def number_text(value: object) -> str:
    """The text of one cell value. A whole float shows without «.0» and a long fraction is cut to SHOWN_DECIMALS (an
    age of 121.4795… shows 121.48; the query can ask for whole years with FLOOR). An int, a bool and a string keep
    str(): ids and years must not change. A Decimal keeps its own scale unless it has more than SHOWN_DECIMALS."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):  # NaN and infinity keep their own text
            return str(value)
        if value.is_integer():
            return str(int(value))
        if round(value, SHOWN_DECIMALS) == 0:  # a tiny value must not read as zero
            return str(value)
        return format(round(value, SHOWN_DECIMALS), "f").rstrip("0").rstrip(".")
    if isinstance(value, Decimal):
        exponent = value.as_tuple().exponent
        if isinstance(exponent, int) and exponent < -SHOWN_DECIMALS:
            return format(round(value, SHOWN_DECIMALS), "f")
    return str(value)


def cell_of(value: object) -> dict[str, Any]:
    """One table cell: None is an empty cell; numbers are right-aligned by the template."""
    numeric = isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)
    return {"text": number_text(value), "numeric": numeric}


def cells_of(row: Sequence[object], labels: Sequence[str] = ()) -> list[dict[str, Any]]:
    """One table row: the cells, each told whether the cell before it is a number (that column gets left padding, so a
    right-aligned number does not touch the next column; UI_RULES 4)."""
    cells = [cell_of(value) for value in row]
    for index, cell in enumerate(cells):  # the label is what a row shows in front of the value on a phone (card form)
        if index < len(labels):
            cell["label"] = labels[index]
    for before, cell in zip(cells, cells[1:], strict=False):
        cell["after_number"] = bool(before["numeric"])
    return cells


def reason_line(status: str, reason: str) -> str:
    """The Mongolian line for a run that is not ok. ws_run's reasons are English and may echo viewer text, so they are
    never shown; "unavailable" is split into «no views» and «not ready» by the reason's own constant."""
    if status == "unavailable" and reason == sqlanswer.NO_VIEWS_REASON:
        return TABLE_REASONS["no_views"]
    return TABLE_REASONS.get(status, TABLE_REASONS["refused"])
