"""Matches a React page path to the old (app, url name, kwargs) vocabulary that the active rules read.

The React pages have no Django route any more, so Django's resolve() answers 404 for them. This module keeps the
answer without the resolver: an explicit table of the React address patterns, each with the old app_name and url_name.
Plain Python, no Django import.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

_TOKEN = re.compile(r"<(int|slug|str|uuid):(\w+)>")
# The same shapes as Django's path converters: int is [0-9]+, slug [-a-zA-Z0-9_]+, str [^/]+ and uuid as below.
_CONVERTERS: dict[str, tuple[str, Callable[[str], object]]] = {
    "int": (r"[0-9]+", int),
    "slug": (r"[-a-zA-Z0-9_]+", str),
    "str": (r"[^/]+", str),
    "uuid": (r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", uuid.UUID),
}


@dataclass(frozen=True)
class SpaMatch:
    app: str  # the old app_name (employees, leave, reports, lists, ...); "" for root pages
    name: str  # the old url_name, e.g. "detail", "report", "calendar"
    kwargs: dict[str, object] = field(default_factory=dict)  # ints as int, uuids as UUID, slugs as str

    @property
    def app_name(self) -> str:
        """The name the Django ResolverMatch used, so the active rules read this object unchanged."""
        return self.app

    @property
    def url_name(self) -> str:
        return self.name


# React address patterns, in Django path syntax, with the old app and url name. The first match wins, so a literal
# address comes before a parameter that could also match it (/lists/meaning/ before /lists/<str:slug>/).
ROUTES: tuple[tuple[str, str, str], ...] = (
    ("/", "", "home"),
    ("/me/", "", "me"),
    ("/me/saved/", "", "me_saved"),
    ("/login", "", "login"),
    ("/password/change", "", "password_change"),
    ("/employees/", "employees", "list"),
    ("/employees/today/", "employees", "today"),
    ("/employees/company/", "employees", "company"),
    ("/employees/new/", "employees", "add"),
    ("/employees/orders/", "employees", "orders"),
    ("/employees/orders/print/", "employees", "orders_print"),
    ("/employees/slots/", "employees", "slots"),
    ("/employees/slots/add/", "employees", "slot_add"),
    ("/employees/slots/<int:pk>/edit/", "employees", "slot_edit"),
    ("/employees/slots/<int:pk>/delete/", "employees", "slot_delete"),
    ("/employees/self-forms/", "employees", "selfforms"),
    ("/employees/self-forms/new/", "employees", "selfform_new"),
    ("/employees/self-forms/<int:pk>/", "employees", "selfform_show"),
    ("/employees/import/", "employees", "import"),
    ("/employees/import/<uuid:pk>/map/", "employees", "import_map"),
    ("/employees/import/<uuid:pk>/preview/", "employees", "import_preview"),
    ("/employees/import/<uuid:pk>/result/", "employees", "import_result"),
    ("/employees/<int:pk>/", "employees", "detail"),
    ("/leave/", "leave", "list"),
    ("/leave/requests/", "leave", "requests"),
    ("/leave/requests/<int:pk>/", "leave", "request_detail"),
    ("/leave/balances/", "leave", "balances"),
    ("/leave/calendar/", "leave", "calendar"),
    ("/leave/holidays/", "leave", "holidays"),
    ("/leave/settings/", "leave", "settings"),
    ("/recruitment/", "recruitment", "vacancies"),
    ("/recruitment/vacancies/<int:pk>/", "recruitment", "vacancy_detail"),
    ("/recruitment/candidates/<int:pk>/", "recruitment", "candidate_detail"),
    ("/recruitment/purge/", "recruitment", "purge"),
    ("/reports/", "reports", "catalogue"),
    ("/reports/<slug:key>/", "reports", "report"),
    ("/reports/<slug:key>/print/", "reports", "print"),
    ("/logs/", "logs", "employee"),
    ("/logs/system/", "logs", "system"),
    ("/lists/", "lists", "index"),
    ("/lists/meaning/", "lists", "meaning"),
    ("/lists/<str:slug>/", "lists", "list"),
    ("/checklists/mine/", "checklists", "mine"),
    ("/assistant/workspace/", "assistant", "workspace"),
    ("/assistant/workspace/<int:pk>/", "assistant", "workspace_tab"),
    ("/assistant/workspace/<int:pk>/print/", "assistant", "ws_print"),
    ("/assistant/saved/", "assistant", "saved_list"),
    ("/assistant/saved/<int:pk>/", "assistant", "saved_page"),
    ("/assistant/saved/<int:pk>/print/", "assistant", "saved_print"),
)


def _compile(pattern: str) -> tuple[re.Pattern[str], tuple[tuple[str, Callable[[str], object]], ...]]:
    """A Django-style address pattern as a regex with named groups, plus the converter of each group."""
    pieces: list[str] = []
    converters: list[tuple[str, Callable[[str], object]]] = []
    position = 0
    for token in _TOKEN.finditer(pattern):
        pieces.append(re.escape(pattern[position : token.start()]))
        shape, convert = _CONVERTERS[token.group(1)]
        pieces.append(f"(?P<{token.group(2)}>{shape})")
        converters.append((token.group(2), convert))
        position = token.end()
    pieces.append(re.escape(pattern[position:]))
    return re.compile("".join(pieces)), tuple(converters)


_COMPILED: tuple[tuple[re.Pattern[str], tuple[tuple[str, Callable[[str], object]], ...], str, str], ...] = tuple(
    (*_compile(pattern), app, name) for pattern, app, name in ROUTES
)


def match_spa_path(path: str) -> SpaMatch | None:
    """The old app and url name of a React page path, or None when no React page has this address.

    The query string and the fragment are ignored. A malformed address (for example "//[") is None.
    """
    try:
        clean = urlsplit(path).path
    except ValueError:
        return None
    for regex, converters, app, name in _COMPILED:
        found = regex.fullmatch(clean)
        if found is not None:
            kwargs = {key: convert(found.group(key)) for key, convert in converters}
            return SpaMatch(app, name, kwargs)
    return None
