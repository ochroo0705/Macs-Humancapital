"""No live module under app/ imports `django.template`, calls `render_to_string`, or registers a tag (P6 Task 6).

Plain helper functions used to live in template-tag modules (`employees/templatetags/hr.py`, `charts.py`,
`logs/templatetags/log_extras.py`). They now sit in plain modules, so the Django template engine is only needed by
the few places listed in EXCEPTIONS. The check reads the code with `ast`, so a word in a comment or a string does
not count. Tests, migrations, the retirement tool and the walker's own skip list are not checked.
"""

import ast
import re
from pathlib import Path

from tests_guard.layering import APP

SKIP = re.compile(
    r"(^|[\\/])(tests?|migrations|migrations_fb|__pycache__|\.mypy_cache)([\\/]|$)"
    r"|test_|tests_|conftest"
)

# Documented exceptions (relative to app/, forward slashes), skipped by the scan. Do not grow this list.
# Neither file imports django.template today; they are kept as the P6 plan documents them (the checklist form
# widget still uses checklists/widgets/*, which TEMPLATES serves).
EXCEPTIONS: frozenset[str] = frozenset(
    {
        "checklists/forms.py",
        "config/settings.py",
    }
)


def _python_files() -> list[Path]:
    files = []
    for path in APP.rglob("*.py"):
        if SKIP.search(str(path.relative_to(APP))):
            continue
        if path.relative_to(APP).as_posix() in EXCEPTIONS:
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
            name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
            if name == "render_to_string":
                found.append(f"line {node.lineno}: render_to_string(...)")
            elif name == "Library":
                found.append(f"line {node.lineno}: Library(...) tag registration")
    return found


def test_no_live_module_imports_django_template() -> None:
    problems = {}
    for path in _python_files():
        hits = _violations(path)
        if hits:
            problems[path.relative_to(APP).as_posix()] = hits
    assert not problems, "plain modules must not use the Django template engine (move the helper out):\n" + "\n".join(
        f"{rel}: {', '.join(hits)}" for rel, hits in sorted(problems.items())
    )

