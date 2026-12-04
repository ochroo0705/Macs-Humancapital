"""The table's address parameters as data: what a page, export or save request asks for, with no request, no database
and no template in it. The views (ws_views) read the address once into a TableQuery, then ask this module for the
Spec it means.

Rules kept from the table pane: an unknown column, operator or direction is dropped; a NUL in a value is dropped; the
group named N (the count) cannot be grouped; at most MAX_SORTS sort keys and MAX_FILTERS filters; a page that is not a
small whole number, or above MAX_PAGE, is page 0. A value may contain "|": only the first two are separators.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from assistant.ws_limits import MAX_PAGE
from assistant.ws_sql import COUNT_NAME, OPS, Filter, Spec, spec_from_json, spec_to_json

MAX_SORTS = 5  # the table offers up to five sort keys (UI_RULES 4b)
MAX_FILTERS = 10  # the most filters one request may carry
_PAGE_DIGITS = re.compile(r"[0-9]{1,6}")  # ASCII digits only: int() of other digit forms can raise


@dataclass(frozen=True)
class TableQuery:
    """The address parameters of one table request, as text. `page`, `group` and `fcol`/`fop`/`fval` keep the raw
    value (None or "" when absent); `sort`, `f` and `cols` keep every repeated value in order."""

    page: str | None = None
    sort: tuple[str, ...] = ()
    f: tuple[str, ...] = ()
    cols: tuple[str, ...] = ()
    group: str | None = None
    fcol: str = ""
    fop: str = ""
    fval: str = ""
    view: str = ""

    @classmethod
    def from_get(cls, get: Any) -> TableQuery:
        """The query of a request's GET or POST data (a Django QueryDict)."""
        return cls(
            page=get.get("page"),
            sort=tuple(get.getlist("sort")),
            f=tuple(get.getlist("f")),
            cols=tuple(get.getlist("cols")),
            group=get.get("group"),
            fcol=get.get("fcol") or "",
            fop=get.get("fop") or "",
            fval=get.get("fval") or "",
            view=get.get("view") or "",
        )

    @property
    def explicit(self) -> bool:
        """True when the address names any of the table parameters (page, sort, f, cols, group). A stray parameter such
        as a cache-buster or view does not count: it must not stop the saved settings from being restored."""
        return self.page is not None or bool(self.sort) or bool(self.f) or bool(self.cols) or self.group is not None


def page_of(raw: str | None) -> int:
    """The 0-based page from the address. Anything that is not a small whole number, or above MAX_PAGE, is page 0."""
    if raw is None or not _PAGE_DIGITS.fullmatch(raw.strip()):
        return 0
    page = int(raw.strip())
    return page if page <= MAX_PAGE else 0


def _known(name: object, usable: tuple[str, ...]) -> str:
    """The usable column with this name (case-insensitive), or "" when it is not one."""
    if not isinstance(name, str):
        return ""
    wanted = name.strip().upper()
    return wanted if wanted in usable else ""


def _no_nul(text: str) -> bool:
    """A NUL in a value is never kept: it cannot be sent to the database as text, so the value is dropped."""
    return "\x00" not in text


def spec_of(query: TableQuery, usable: tuple[str, ...]) -> Spec:
    """The Spec the address asks for. Unknown columns, ops and directions, NUL values and the group name N are dropped
    here; the caller also round-trips the result through spec_from_json (bad numbers, long text)."""
    columns: list[str] = []
    for raw in query.cols:
        columns.extend(name for name in (_known(part, usable) for part in raw.split(",")) if name)

    sort: list[tuple[str, str]] = []
    for raw in query.sort:
        name, _sep, direction = raw.partition(":")
        column = _known(name, usable)
        direction = direction.strip().lower()
        if column and direction in ("asc", "desc") and column not in dict(sort) and len(sort) < MAX_SORTS:
            sort.append((column, direction))

    filters: list[Filter] = []
    for raw in query.f:
        parts = raw.split("|", 2)  # a value may itself contain "|": only the first two are separators
        column = _known(parts[0], usable) if len(parts) == 3 else ""
        if column and parts[1] in OPS and _no_nul(parts[2]):
            filters.append(Filter(column, parts[1], parts[2]))
    # The filter form's own fields add one filter: column, operator and value.
    added = _known(query.fcol, usable)
    if added and query.fop in OPS and _no_nul(query.fval):
        filters.append(Filter(added, query.fop, query.fval))

    group = _known(query.group, usable)
    if group == COUNT_NAME:  # the count uses that name, so it cannot be grouped
        group = ""
    return Spec(
        columns=tuple(dict.fromkeys(columns)),
        filters=tuple(filters[:MAX_FILTERS]),
        sort=tuple(sort),
        group_by=group,
    )


def effective_spec(query: TableQuery, saved: str, columns: tuple[str, ...], usable: tuple[str, ...]) -> Spec:
    """The Spec a table address or an export address means: the parameters in the address when it names any, else the
    saved settings. Dropped what the saved SQL does not have, as the table pane does."""
    spec = spec_of(query, usable) if query.explicit else spec_from_json(saved, columns)
    return spec_from_json(spec_to_json(spec), columns)  # drops what the saved SQL does not have, bad numbers, long text
