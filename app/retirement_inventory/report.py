"""Classifies every Django route, builds the whole inventory as plain data, and writes the generated JSON and Markdown.

Route classes: page-replaced (React serves the path), needs-api (React calls it, or Python reverses it), dead (no literal
caller found; this is not proof of dead code), unclear (reserved for a ruling). OVERRIDES wins over all of them.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from retirement_inventory.admin_scan import collect_admin, find_admin_refs, find_logentry_users
from retirement_inventory.callers import find_handoffs, find_path_callers, find_reverse_callers
from retirement_inventory.coupling import find_banned_imports
from retirement_inventory.paths import APP, REPO, rel
from retirement_inventory.po_scan import msgid_uses, template_or_admin_only, unused_msgids
from retirement_inventory.routes import RouteRow, collect_routes
from retirement_inventory.static_scan import collect_static
from retirement_inventory.templates_scan import (
    collect_templates,
    find_dynamic_includes,
    find_render_calls,
)

CLASSES: tuple[str, ...] = ("page-replaced", "needs-api", "dead", "unclear")

# Route pattern -> (class, note). Filled with the P3 items from the design; may change after the user's review.
OVERRIDES: dict[str, tuple[str, str]] = {
    "login/": ("needs-api", "P3 auth: React LoginPage exists (App.tsx /login, posts /api/v1/auth/login) but /login is not in PORTED, so switch it on"),
    "logout/": ("needs-api", "P3 auth"),
    "password/change/": ("needs-api", "P3 auth"),
    "i18n/setlang/": ("dead", "React has its own text"),
    "apply/<str:token>/": ("dead", "React serves /apply, API under /api/v1/apply"),
    "apply/<str:token>/draft/": ("dead", "React serves /apply, API under /api/v1/apply"),
    "apply/^[\\s\\S]*$": ("dead", "React serves /apply, API under /api/v1/apply"),
    "^media/(?P<path>.*)$": ("needs-api", "P3: media behind /api"),
}

_REQUIRED_SECTIONS: tuple[str, ...] = (
    "routes",
    "templates",
    "static",
    "admin",
    "admin_refs",
    "logentry_users",
    "banned_imports",
    "handoffs",
    "dynamic_includes",
    "translations",
)

_OUT_DIR = REPO / "docs" / "superpowers" / "specs"
JSON_PATH = _OUT_DIR / "2026-12-04-django-ui-retirement-inventory.json"
MD_PATH = _OUT_DIR / "2026-12-04-django-ui-retirement-inventory.md"


@dataclass
class RouteClass:
    row: RouteRow
    klass: str
    path_callers: list[str]
    reverse_callers: list[str]
    note: str


def classify(
    rows: list[RouteRow],
    path_callers: dict[str, list[str]],
    reverse_callers: dict[str, list[str]],
) -> list[RouteClass]:
    """Give each route its class: OVERRIDES first, then ported, then any caller, else dead."""
    out: list[RouteClass] = []
    for row in rows:
        callers_p = list(path_callers.get(row.pattern, []))
        callers_r = list(reverse_callers.get(row.pattern, []))
        if row.pattern in OVERRIDES:
            klass, note = OVERRIDES[row.pattern]
        elif row.ported:
            klass, note = "page-replaced", "React serves this path"
        elif [c for c in callers_p if not c.startswith("static-js:")] or callers_r:
            # A caller in the old Django JS (static-js:) goes away with the old UI, so it does not make a route live.
            klass, note = "needs-api", ""
        else:
            klass, note = "dead", "no literal caller found (not proof of dead code)"
        out.append(RouteClass(row, klass, callers_p, callers_r, note))
    return out


_URL_TAG = re.compile(r"\{%\s*url\s+[\"']([^\"']+)[\"']")
_REVERSE_CALL = re.compile(r"(?:reverse|reverse_lazy|redirect)\(\s*[\"']([^\"']+)[\"']")


def _named_uses() -> dict[str, list[str]]:
    """Route name -> "file:line" where a {% url %} tag (templates) or a reverse()/redirect() call (any non-test app
    Python, not only protected code) names it. callers.py reads neither in full, so this is a separate, name-only
    signal; a namespace such as "apply:form" is reduced to "form", so it can over-match a name used by another app."""
    found: dict[str, list[str]] = {}
    for path in sorted(APP.rglob("*")):
        parts = path.relative_to(APP).parts
        if path.suffix not in (".html", ".py") or "node_modules" in parts or parts[0] == "retirement_inventory":
            continue
        if path.suffix == ".py" and any(p.startswith(("tests", "test_", "migrations")) for p in parts):
            continue
        pattern = _URL_TAG if path.suffix == ".html" else _REVERSE_CALL
        text = path.read_text(encoding="utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), start=1):
            for match in pattern.finditer(line):
                name = match.group(1).rsplit(":", 1)[-1]
                found.setdefault(name, []).append(f"{rel(path)}:{number}")
    return found


def _is_old_ui_caller(location: str) -> bool:
    """True for a "file:line" in an old Django template, a views*.py module or the old Django JavaScript."""
    file = location.rsplit(":", 1)[0]
    name = file.rsplit("/", 1)[-1]
    if file.endswith(".html") or name.startswith("views") or name.endswith("_views.py"):
        return True
    return file.startswith("app/static/js/") and file.endswith(".js")


def _named_cell(route: dict[str, Any]) -> str:
    old, live = route["named_in_old_ui"], route["named_in_live"]
    old_part = f"old UI {len(old)}" + (f" (e.g. {old[0]})" if old else "")
    live_part = f"live {len(live)}" + (f" (e.g. {live[0]})" if live else "")
    return f"{old_part}; {live_part}"


def _route_dict(item: RouteClass, named_in: list[str]) -> dict[str, Any]:
    row = item.row
    return {
        "pattern": row.pattern,
        "name": row.name,
        "view": row.view,
        "module": row.module,
        "app": row.app,
        "ported": row.ported,
        "class": item.klass,
        "override": row.pattern in OVERRIDES,
        "path_callers": item.path_callers,
        "reverse_callers": item.reverse_callers,
        "named_in": named_in,
        "named_in_old_ui": [loc for loc in named_in if _is_old_ui_caller(loc)],
        "named_in_live": [loc for loc in named_in if not _is_old_ui_caller(loc)],
        "note": item.note,
    }


def build() -> dict[str, Any]:
    """Run every scanner and return the whole inventory as plain data. Django must be set up first."""
    routes = collect_routes()
    path_callers = {row.pattern: find_path_callers(row) for row in routes}
    reverse_callers = {row.pattern: find_reverse_callers(row) for row in routes}
    classes = classify(routes, path_callers, reverse_callers)
    named = _named_uses()

    uses = msgid_uses()
    return {
        "routes": [
            _route_dict(item, named.get(item.row.name, []) if item.row.name else [])
            for item in classes
        ],
        "templates": [asdict(row) for row in collect_templates()],
        "render_calls": [asdict(call) for call in find_render_calls()],
        "dynamic_includes": [{"file": f, "line": n} for f, n in find_dynamic_includes()],
        "static": [asdict(row) for row in collect_static()],
        "admin": [asdict(row) for row in collect_admin()],
        "admin_refs": find_admin_refs(),
        "logentry_users": find_logentry_users(),
        "banned_imports": [asdict(v) for v in find_banned_imports()],
        "handoffs": find_handoffs(),
        "translations": {
            "only_templates_or_admin": template_or_admin_only(uses),
            "unused": unused_msgids(uses),
            "total": len(uses),
        },
    }


def assert_complete(inv: dict[str, Any]) -> None:
    """Raise AssertionError listing every problem: a missing section, an unclassified route, or a missing 'welcome' app."""
    from django.conf import settings

    problems: list[str] = []
    for section in _REQUIRED_SECTIONS:
        if section not in inv:
            problems.append(f"inventory is missing section '{section}'")
    for route in inv.get("routes", []):
        if route.get("class") not in CLASSES:
            problems.append(f"route {route.get('pattern')!r} has no class")
    if "welcome" not in settings.INSTALLED_APPS:
        problems.append("the 'welcome' app is not in INSTALLED_APPS: run with PUBLIC_WELCOME=true")
    if problems:
        raise AssertionError("; ".join(problems))


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(headers: Iterable[str], rows: Iterable[Iterable[object]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(list(headers))]
    lines.extend("| " + " | ".join(_cell(c) for c in row) + " |" for row in rows)
    return lines


def _counts(inv: dict[str, Any]) -> dict[str, Any]:
    route_classes = {klass: 0 for klass in CLASSES}
    for route in inv["routes"]:
        route_classes[route["class"]] += 1
    template_kinds: dict[str, int] = {}
    for tpl in inv["templates"]:
        template_kinds[tpl["kind"]] = template_kinds.get(tpl["kind"], 0) + 1
    static_kinds: dict[str, int] = {}
    for item in inv["static"]:
        static_kinds[item["kind"]] = static_kinds.get(item["kind"], 0) + 1
    admin_covered = sum(1 for row in inv["admin"] if row["covered_by"])
    dead_named = sum(1 for r in inv["routes"] if r["class"] == "dead" and r["named_in"])
    dead_live = sum(1 for r in inv["routes"] if r["class"] == "dead" and r["named_in_live"])
    return {
        "dead_routes_named_elsewhere": dead_named,
        "dead_routes_with_live_callers": dead_live,
        "routes_total": len(inv["routes"]),
        "routes_by_class": route_classes,
        "templates_total": len(inv["templates"]),
        "templates_by_kind": template_kinds,
        "static_total": len(inv["static"]),
        "static_by_kind": static_kinds,
        "admin_total": len(inv["admin"]),
        "admin_covered": admin_covered,
        "admin_uncovered": len(inv["admin"]) - admin_covered,
        "admin_refs": len(inv["admin_refs"]),
        "logentry_users": len(inv["logentry_users"]),
        "banned_imports": len(inv["banned_imports"]),
        "handoffs": len(inv["handoffs"]),
        "dynamic_includes": len(inv["dynamic_includes"]),
        "translations_total": inv["translations"]["total"],
        "translations_only_templates_or_admin": len(inv["translations"]["only_templates_or_admin"]),
        "translations_unused": len(inv["translations"]["unused"]),
    }


def _summary_lines(counts: dict[str, Any]) -> list[str]:
    def fmt(mapping: dict[str, int]) -> str:
        return ", ".join(f"{k}: {v}" for k, v in mapping.items())

    return [
        f"- Routes: {counts['routes_total']} ({fmt(counts['routes_by_class'])}); of the dead ones, "
        f"{counts['dead_routes_named_elsewhere']} are named by a {{% url %}} tag or a reverse()/redirect() call "
        "outside protected code (see the 'Named in' column)",
        f"- Dead routes with live callers (examine first in P3): {counts['dead_routes_with_live_callers']}",
        f"- Templates: {counts['templates_total']} ({fmt(counts['templates_by_kind'])})",
        f"- Static files: {counts['static_total']} ({fmt(counts['static_by_kind'])})",
        f"- Admin rows: {counts['admin_total']} (covered: {counts['admin_covered']}, uncovered: {counts['admin_uncovered']})",
        f"- Admin references outside admin.py: {counts['admin_refs']}; LogEntry users: {counts['logentry_users']}",
        f"- Banned imports (P2 allow-list): {counts['banned_imports']}",
        f"- React hand-offs to the old UI: {counts['handoffs']}",
        f"- Dynamic includes (cannot be resolved statically): {counts['dynamic_includes']}",
        f"- Translations: {counts['translations_total']} msgids; only used by templates or admin.py: "
        f"{counts['translations_only_templates_or_admin']}; no use under app/: {counts['translations_unused']}",
    ]


def _is_unreferenced_template(tpl: dict[str, Any]) -> bool:
    return (
        not tpl["py_refs"]
        and not tpl["template_refs"]
        and not tpl["dynamic_refs"]
        and tpl["kind"] not in ("error", "admin")
    )


def _is_unreferenced_static(item: dict[str, Any]) -> bool:
    return not (item["template_refs"] or item["settings_refs"] or item["web_refs"] or item["static_refs"])


def render_markdown(inv: dict[str, Any]) -> str:
    counts = _counts(inv)
    out: list[str] = [
        "# Django UI retirement inventory (generated)",
        "",
        "Generated by `PYTHONPATH=app PUBLIC_WELCOME=true .venv\\Scripts\\python.exe -m retirement_inventory`. Read-only scan.",
        "",
        "## Summary",
        "",
        *_summary_lines(counts),
        "",
        "`dead` means no literal caller was found by the scan. It is not proof that a route is unused: callers built at "
        "run time, bookmarks and other systems are invisible to it.",
        "",
        "## Routes by app",
        "",
    ]

    by_app: dict[str, list[dict[str, Any]]] = {}
    for route in inv["routes"]:
        by_app.setdefault(route["app"], []).append(route)
    for app in sorted(by_app):
        out.append(f"### {app}")
        out.append("")
        rows = [
            (
                r["pattern"],
                r["view"],
                r["class"] + (" (override)" if r["override"] else ""),
                f"{len(r['path_callers'])} path / {len(r['reverse_callers'])} reverse",
                _named_cell(r),
                r["note"],
            )
            for r in sorted(by_app[app], key=lambda r: r["pattern"])
        ]
        out.extend(_table(["Pattern", "View", "Class", "Callers", "Named in (old UI / live)", "Note"], rows))
        out.append("")

    out.append("## Templates")
    out.append("")
    out.extend(
        _table(
            ["Name", "Kind", "Rendered by (Python)", "Extended or included by", "Flag"],
            [
                (
                    t["name"],
                    t["kind"],
                    ", ".join([*t["py_refs"], *(f"dynamic: {ref}" for ref in t["dynamic_refs"])]) or "-",
                    ", ".join(t["template_refs"]) or "-",
                    "unreferenced" if _is_unreferenced_template(t) else "",
                )
                for t in sorted(inv["templates"], key=lambda t: t["name"])
            ],
        )
    )
    out.append("")

    out.append("## Static files")
    out.append("")
    out.extend(
        _table(
            ["Path", "Kind", "Referenced by", "Flag"],
            [
                (
                    s["path"],
                    s["kind"],
                    "; ".join([*s["template_refs"], *s["settings_refs"], *s["web_refs"], *s["static_refs"]]) or "-",
                    "unreferenced" if _is_unreferenced_static(s) else "",
                )
                for s in sorted(inv["static"], key=lambda s: s["path"])
            ],
        )
    )
    out.append("")

    out.append("## Admin")
    out.append("")
    out.extend(
        _table(
            ["Model", "Admin class", "Covered by", "Rights overrides"],
            [
                (
                    a["model"],
                    a["admin_class"],
                    ", ".join(a["covered_by"]) or "none",
                    "; ".join(a["overrides"]) or "-",
                )
                for a in inv["admin"]
            ],
        )
    )
    out.append("")

    out.append("## Admin references and LogEntry users")
    out.append("")
    out.append("Lines outside admin.py and tests that still reach into the Django admin:")
    out.append("")
    out.extend(f"- `{line}`" for line in inv["admin_refs"]) if inv["admin_refs"] else out.append("- none")
    out.append("")
    out.append("Lines outside tests and migrations that write or read the admin log:")
    out.append("")
    out.extend(f"- `{line}`" for line in inv["logentry_users"]) if inv["logentry_users"] else out.append("- none")
    out.append("")

    out.append("## Banned imports (P2 allow-list)")
    out.append("")
    if inv["banned_imports"]:
        for v in inv["banned_imports"]:
            names = ", ".join(v["names"]) if v["names"] else "(module import)"
            out.append(f"- `{v['file']}:{v['line']}` imports `{v['module']}` ({names})")
    else:
        out.append("- none")
    out.append("")

    out.append("## React hand-offs")
    out.append("")
    out.extend(f"- `{hit}`" for hit in inv["handoffs"]) if inv["handoffs"] else out.append("- none")
    out.append("")

    out.append("## Translations")
    out.append("")
    only = inv["translations"]["only_templates_or_admin"]
    out.append(f"Msgids used only by templates or admin.py: {len(only)}. First 20:")
    out.append("")
    out.extend(f"- `{msgid}`" for msgid in only[:20]) if only else out.append("- none")
    out.append("")
    unused = inv["translations"]["unused"]
    out.append(
        f"Msgids with no use under app/: {len(unused)}. These may still be used by React (web/src) or be Django "
        "built-in strings, so they are not proof of dead text."
    )
    out.append("")

    out.append("## Rulings needed from the user")
    out.append("")
    out.append("Admin rows with no React screen (empty covered_by):")
    out.append("")
    uncovered = [a for a in inv["admin"] if not a["covered_by"]]
    out.extend(
        f"- `{a['model']}` (admin class `{a['admin_class']}`), overrides: {'; '.join(a['overrides']) or 'none'}"
        for a in uncovered
    ) if uncovered else out.append("- none")
    out.append("")
    out.append("Routes classed by an override, or unclear:")
    out.append("")
    ruled = [r for r in inv["routes"] if r["override"] or r["class"] == "unclear"]
    out.extend(f"- `{r['pattern']}` → {r['class']} ({r['note']})" for r in ruled) if ruled else out.append("- none")
    out.append("")
    out.append("Dynamic includes (template name is a variable, so the scan cannot follow it):")
    out.append("")
    out.extend(f"- `{d['file']}:{d['line']}`" for d in inv["dynamic_includes"]) if inv["dynamic_includes"] else out.append("- none")
    out.append("")
    return "\n".join(out)


def main() -> None:
    inv = build()
    assert_complete(inv)
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(inv, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    MD_PATH.write_text(render_markdown(inv), encoding="utf-8")
    counts = _counts(inv)
    print(f"Wrote {JSON_PATH.relative_to(REPO).as_posix()}")
    print(f"Wrote {MD_PATH.relative_to(REPO).as_posix()}")
    for line in _summary_lines(counts):
        print(line)
