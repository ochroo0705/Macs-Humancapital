"""Layering guard, rule v1 (P2 of the Django UI retirement).

The API, services, MCP and SQL-governance code must not import Django view
modules, the Django admin, Django template helpers or unfold. Django forms
(``django.forms`` and every ``<app>.forms`` module) are allowed: they are the
validation layer. This is a standalone port of the retirement inventory scanner
(``app/retirement_inventory/coupling.py``); it must not import that package,
because it is deleted in a later phase.

Existing violations are listed in ``layering_allowlist.txt``. Lines may only be
removed from that file, never added.
"""

import ast
from dataclasses import dataclass
from pathlib import Path

REPO: Path = Path(__file__).resolve().parents[2]
APP: Path = REPO / "app"

PROTECTED_TOP_DIRS = frozenset({"api", "hr_mcp", "hr_sql", "ai_client", "adminpanel"})
EXCLUDED_DIR_NAMES = frozenset({"management", "retirement_inventory"})
EXCLUDED_FILE_NAMES = frozenset({"admin.py"})
BANNED_PREFIXES = (
    "django.contrib.admin",
    "django.contrib.messages",
    "django.template",
    "unfold",
)
# hr_sql.views is a database-view module, not a Django view module.
NOT_A_VIEW_MODULES = frozenset({"hr_sql.views"})


@dataclass(frozen=True)
class Violation:
    file: str
    line: int
    module: str
    names: tuple[str, ...]


def rel(p: Path) -> str:
    """Return the path relative to the repo root, with forward slashes."""
    p = Path(p)
    try:
        return p.resolve().relative_to(REPO).as_posix()
    except ValueError:
        # Outside the repo (for example a temporary test tree): keep the path as given.
        return p.as_posix()


def key(v: Violation) -> str:
    """Return the allow-list key for a violation: ``<repo-relative file> | <module>``."""
    return f"{v.file} | {v.module}"


def is_protected(path: Path, root: Path = APP) -> bool:
    """Return True when a file belongs to the protected set.

    Protected: anything under app/api, hr_mcp, hr_sql, ai_client, adminpanel;
    any directory named services; any models.py. Test, migration, management
    and retirement_inventory paths are excluded, and so are admin.py files.
    """
    path = Path(path)
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        parts = path.parts
    if any(p.startswith("tests") or p.startswith("migrations") for p in parts):
        return False
    if any(p in EXCLUDED_DIR_NAMES for p in parts):
        return False
    if parts and parts[-1] in EXCLUDED_FILE_NAMES:
        return False
    if parts and parts[-1].startswith("test_"):
        return False
    if parts and parts[-1] == "models.py":
        return True
    if len(parts) > 1 and parts[0] in PROTECTED_TOP_DIRS:
        return True
    return "services" in parts[:-1]


def _last_component_banned(dotted: str) -> bool:
    last = dotted.split(".")[-1]
    return last.startswith("views") or last.endswith("_views") or last == "admin"


def _module_banned(module: str, names: tuple[str, ...]) -> bool:
    if module in NOT_A_VIEW_MODULES:
        return False
    # A module inside a services package is a service by definition (reports.services.saved_views is not a Django view).
    if "services" in module.split("."):
        return False
    if _last_component_banned(module):
        return True
    for prefix in BANNED_PREFIXES:
        if module == prefix or module.startswith(prefix + "."):
            return True
    if module == "django.shortcuts" and "render" in names:
        return True
    if module == "django.contrib" and "messages" in names:
        return True
    if module == "django" and "template" in names:  # from django import template
        return True
    for name in names:
        if name == "views" and module == "hr_sql":
            continue
        if module.split(".")[-1] == "services":
            continue  # `from reports.services import saved_views`
        if _last_component_banned(name):
            return True
    return False


def _violations_in(path: Path) -> list[Violation]:
    file_rel = rel(path)
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError as exc:
        return [Violation(file=file_rel, line=exc.lineno or 1, module="<syntax error>", names=())]

    found: list[Violation] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            names = tuple(alias.name for alias in node.names)
            if _module_banned(module, names):
                found.append(Violation(file_rel, node.lineno, module, names))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if _module_banned(alias.name, ()):
                    found.append(Violation(file_rel, node.lineno, alias.name, ()))
    return found


def find_violations(root: Path = APP) -> list[Violation]:
    """List banned imports in every protected, non-test .py file under root."""
    results: list[Violation] = []
    for path in sorted(Path(root).rglob("*.py")):
        if any(p.startswith(".") or p == "node_modules" for p in path.relative_to(root).parts):
            continue
        if not is_protected(path, root=root):
            continue
        results.extend(_violations_in(path))
    return results


def load_allowlist(path: Path) -> list[str]:
    """Return the ``file | module`` part of each allow-list line.

    Lines have the form ``file | module | tag``. ``#`` comment lines and blank
    lines are ignored.
    """
    keys: list[str] = []
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        keys.append(f"{parts[0]} | {parts[1]}")
    return keys
