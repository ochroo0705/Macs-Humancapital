"""One-click follow-up questions under the workspace chat box (the «chips»).

A new user does not know what to type, so the chat offers a few next steps that fit the table that is open: an age
column when the table has birth dates, a grouping when it has departments, a chart when it is grouped. An empty tab
gets a few starter questions instead. Pure Python on the saved SQL; no database run. Each chip is (label, text): the
label is what the button says, the text is what is sent as the viewer's line when it is clicked. The Mongolian is an
agent draft and needs a native read.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

import sqlglot
from sqlcore.firebird import Firebird
from sqlglot import exp

if TYPE_CHECKING:
    from assistant.models import WorkspaceVersion

MAX_CHIPS = 4

logger = logging.getLogger(__name__)

STARTERS: tuple[tuple[str, str], ...] = (
    ("Хэлтэс бүрийн ажилтны тоо", "хэлтэс бүрийн ажиллаж байгаа ажилтны тоог харуул"),
    ("Энэ жил ажилд орсон", "энэ жил ажилд орсон ажилтнуудыг харуул"),
    ("Төрсөн жилээр бүлэглэх", "ажилчдыг төрсөн жилээр нь бүлэглэж харуул"),
)

AGE = ("Нас нэмэх", "нас нэмж харуул")
YEARS_WORKED = ("Ажилласан жил нэмэх", "ажилласан жил нэмж харуул")
BY_DEPARTMENT = ("Хэлтсээр бүлэглэх", "хэлтсээр бүлэглэж харуул")
CHART = ("График харах", "график харуул")


def _outputs(sql: str) -> set[str]:
    """Upper-case names of the columns the outermost SELECT gives. An empty set when the SQL cannot be read."""
    try:
        tree = sqlglot.parse_one(sql.strip().rstrip(";"), dialect=Firebird)
        return {name.upper() for name in tree.named_selects} if isinstance(tree, exp.Select) else set()
    except Exception:
        return set()


def suggestions(sql: str, group: str, has_chart: bool) -> list[tuple[str, str]]:
    """The chips for the open table: `sql` is the current version's SQL ("" for an empty tab), `group` the column the
    table groups its rows under now ("" for none) and `has_chart` whether the version already has a chart. At most
    MAX_CHIPS; none that the table already has."""
    if not sql.strip():
        return list(STARTERS)
    outputs = _outputs(sql)
    text = sql.upper()
    chips: list[tuple[str, str]] = []
    if "BIRTH_DATE" in text and not any(name == "AGE" or name.startswith("AGE_") for name in outputs):
        chips.append(AGE)
    if "HIRE_DATE" in text and not any(name.startswith(("YEARS", "TENURE", "SENIORITY")) for name in outputs):
        chips.append(YEARS_WORKED)
    if "DEPARTMENT_NAME" in outputs and group.upper() != "DEPARTMENT_NAME":
        chips.append(BY_DEPARTMENT)
    if group and not has_chart:
        chips.append(CHART)
    return chips[:MAX_CHIPS]


def chips_of(version: WorkspaceVersion | None) -> list[tuple[str, str]]:
    """The follow-up chips for a tab's current version: the starters for an empty tab (None), else `suggestions` on the
    version's SQL, the grouping saved in its settings and whether it has a chart. Never raises: the chat shows none on a
    failure, and the failure is logged by its exception name only."""
    try:
        if version is None:
            return suggestions("", "", False)
        saved = json.loads(version.settings) if version.settings else {}
        group = str(saved.get("group_by") or "") if isinstance(saved, dict) else ""
        return suggestions(version.sql, group, bool(version.chart))
    except Exception as exc:
        logger.warning("workspace chips failed: %s", type(exc).__name__)
        return []
