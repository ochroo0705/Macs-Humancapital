"""The conditions of a workspace table's saved SQL in plain Mongolian words.

An HR user cannot read SQL, so the table shows «Ажиллаж байгаа · Төрсөн огноо бүртгэлтэй» above the rows instead. Only
the top-level conditions of the outermost WHERE are named, by the column labels the page already shows; anything
harder to say plainly (OR groups, sub-queries, EXISTS) is counted as «N нэмэлт нөхцөл» rather than guessed. Never
raises: SQL that cannot be read gives no lines. The Mongolian texts are agent drafts and need a native read.
"""

from __future__ import annotations

import sqlglot
from sqlcore.firebird import Firebird
from sqlglot import exp

FLAG_COLUMNS = frozenset({"WORKING"})  # 1/0 columns that read best as just their label («Ажиллаж байгаа»)
MAX_LINES = 6  # conditions named; the rest are counted
MAX_LIST = 3  # values named in an IN (...) list
EXTRA = "{count} нэмэлт нөхцөл"
ROWS_LIMIT = "Эхний {count} мөр"
EXTRA_UNREADABLE = "Нэмэлт нөхцөл"

_COMPARE = {exp.GT: ">", exp.GTE: "≥", exp.LT: "<", exp.LTE: "≤", exp.EQ: "=", exp.NEQ: "≠"}


def _and_parts(node: exp.Expr) -> list[exp.Expr]:
    if isinstance(node, exp.Paren):
        return _and_parts(node.this)
    if isinstance(node, exp.And):
        return _and_parts(node.left) + _and_parts(node.right)
    return [node]


def _label(node: exp.Expr, names: dict[str, str]) -> str:
    """«Label» for a plain column, "" for anything else (an expression has no label to say)."""
    if isinstance(node, exp.Column):
        return "«" + names.get(node.name.upper(), node.name) + "»"
    return ""


def _value(node: exp.Expr) -> str:
    """A literal as written; a computed value (a date worked out from today) is only called computed."""
    if isinstance(node, exp.Literal):
        return node.name
    if isinstance(node, exp.Neg) and isinstance(node.this, exp.Literal):
        return "-" + node.this.name
    return "тооцоолсон утга"


def _say(part: exp.Expr, names: dict[str, str]) -> str:
    """One condition in words, or "" when it is not plain enough to say."""
    if isinstance(part, exp.Not) and isinstance(part.this, exp.Is) and isinstance(part.this.expression, exp.Null):
        label = _label(part.this.this, names)
        return f"{label} бүртгэлтэй" if label else ""
    if isinstance(part, exp.Is) and isinstance(part.expression, exp.Null):
        label = _label(part.this, names)
        return f"{label} хоосон" if label else ""
    if isinstance(part, (exp.GT, exp.GTE, exp.LT, exp.LTE, exp.EQ, exp.NEQ)):
        left, right = part.left, part.right
        label = _label(left, names)
        if not label or isinstance(right, (exp.Column, exp.Subquery, exp.Select)):
            return ""
        if isinstance(left, exp.Column) and left.name.upper() in FLAG_COLUMNS and isinstance(right, exp.Literal):
            if isinstance(part, exp.EQ):
                return label.strip("«»") if right.name == "1" else f"{label}: үгүй"
            return ""
        return f"{label} {_COMPARE[type(part)]} {_value(right)}"
    if isinstance(part, exp.Like):
        label = _label(part.this, names)
        text = _value(part.expression).strip("%")
        return f"{label} агуулсан «{text}»" if label and isinstance(part.expression, exp.Literal) else ""
    if isinstance(part, exp.In) and not part.args.get("query") and part.expressions:
        label = _label(part.this, names)
        values = [_value(item) for item in part.expressions]
        if not label or any(value == "тооцоолсон утга" for value in values):
            return ""
        shown = ", ".join(values[:MAX_LIST]) + (" …" if len(values) > MAX_LIST else "")
        return f"{label}: {shown}"
    return ""


def plain_conditions(sql: str, names: dict[str, str]) -> list[str]:
    """The conditions of the outermost SELECT's WHERE, in words, in order, plus «Эхний N мөр» for a row limit. `names`
    maps an upper-case column name to the label the page shows. At most MAX_LINES lines; harder conditions are counted
    in one last line. [] when there are none or the SQL cannot be read."""
    try:
        tree = sqlglot.parse_one(sql.strip().rstrip(";"), dialect=Firebird)
        if not isinstance(tree, exp.Select):
            return []
        lines: list[str] = []
        hard = 0
        where = tree.args.get("where")
        for part in _and_parts(where.this) if where is not None else []:
            said = _say(part, names)
            if said:
                lines.append(said)
            else:
                hard += 1
        limit = tree.args.get("limit")
        count = limit.expression if isinstance(limit, exp.Limit) else None
        if isinstance(count, exp.Literal) and count.name.isdigit():
            lines.append(ROWS_LIMIT.format(count=count.name))
        if len(lines) > MAX_LINES:
            hard += len(lines) - MAX_LINES
            lines = lines[:MAX_LINES]
        if hard:
            lines.append(EXTRA.format(count=hard) if lines else EXTRA_UNREADABLE)
        return lines
    except Exception:
        return []
