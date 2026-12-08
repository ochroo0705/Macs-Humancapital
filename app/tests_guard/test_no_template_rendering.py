"""No live Python renders a Django template (P5 Task 12): the pages are React and the errors are JSON.

The check reads the code with `ast`, so a word in a comment or a string does not count. It covers the non-test
code under app/ (tests, migrations and the retirement tool are skipped). What it bans:
- `import django.template` / `from django.template import ...` / `from django import template`;
- calls to `render_to_string`, `get_template`, `select_template`, `TemplateResponse`, and `render(request, ...)`.

The allow-list below names the legitimate cases that remain, each with its reason. Shrink it, do not grow it.
"""

import ast
import re
from pathlib import Path

from tests_guard.layering import APP

SKIP = re.compile(
    r"(^|[\\/])(tests?|migrations|migrations_fb|retirement_inventory|__pycache__|\.mypy_cache)([\\/]|$)"
    r"|test_|tests_|conftest"
)
RENDER_CALLS = frozenset({"render_to_string", "get_template", "select_template", "TemplateResponse"})

# file (relative to app/, forward slashes) -> why it is allowed
ALLOWED: dict[str, str] = {
    # Template-tag libraries: `from django import template` only to register tags. Their Python functions are
    # imported by api/* and services (hr.own_record, mnt, thumb, day_label, charts). The inclusion tags name partials
    # that no page loads any more (base.html went in P5 Task 12): see the stage report.
    "employees/templatetags/charts.py": "tag library; api/company.py imports its functions",
    "employees/templatetags/hr.py": "tag library; api/*, reports and services import its functions",
    "logs/templatetags/log_extras.py": "tag library; api/logs.py imports its label functions",
}


def _python_files() -> list[Path]:
    files = []
    for path in APP.rglob("*.py"):
        if SKIP.search(str(path.relative_to(APP))):
            continue
        files.append(path)
    return files


def _violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "django.template" or alias.name.startswith("django.template."):
                    found.append(f"line {node.lineno}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module == "django.template" or module.startswith("django.template."):
                found.append(f"line {node.lineno}: from {module} import ...")
            elif module == "django" and any(alias.name == "template" for alias in node.names):
                found.append(f"line {node.lineno}: from django import template")
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else None
            if name in RENDER_CALLS:
                found.append(f"line {node.lineno}: {name}(...)")
            elif name == "render" and node.args and isinstance(node.args[0], ast.Name) and node.args[0].id == "request":
                found.append(f"line {node.lineno}: render(request, ...)")
    return found


def test_no_live_python_renders_a_django_template() -> None:
    problems = {}
    for path in _python_files():
        rel = path.relative_to(APP).as_posix()
        hits = _violations(path)
        if hits and rel not in ALLOWED:
            problems[rel] = hits
    assert not problems, "Django templates are rendered by live code (move it to React or the API):\n" + "\n".join(
        f"{rel}: {', '.join(hits)}" for rel, hits in sorted(problems.items())
    )


def test_allow_list_has_no_stale_entries() -> None:
    """Every allowed file still has a violation (so the list shrinks when a tag library goes)."""
    stale = []
    for rel in ALLOWED:
        path = APP / rel
        if not path.is_file() or not _violations(path):
            stale.append(rel)
    assert not stale, "allow-list entries with no violation left (remove them): " + ", ".join(sorted(stale))
