"""Find imports that the React-only protected code must not make (the P2 allow-list)."""

import ast
from dataclasses import dataclass
from pathlib import Path

from retirement_inventory.paths import APP, rel

PROTECTED_TOP_DIRS = frozenset({"api", "hr_mcp", "hr_sql", "ai_client", "adminpanel"})
BANNED_PREFIXES = ("django.contrib.admin", "django.template")


@dataclass(frozen=True)
class Violation:
    file: str
    line: int
    module: str
    names: tuple[str, ...]


def is_protected(path: Path, root: Path = APP) -> bool:
    """Return True when a file belongs to the protected set (spec goal 2).

    Protected: anything under app/api, hr_mcp, hr_sql, ai_client, adminpanel;
    any directory named services; any models.py. Test and migration paths are excluded.
    """
    path = Path(path)
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        parts = path.parts
    if any(p.startswith("tests") or p.startswith("migrations") for p in parts):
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
    return (
        last.startswith("views")
        or last.endswith("_views")
        or last == "forms"
        or last == "admin"
    )


def _module_banned(module: str, names: tuple[str, ...]) -> bool:
    if _last_component_banned(module):
        return True
    for prefix in BANNED_PREFIXES:
        if module == prefix or module.startswith(prefix + "."):
            return True
    if module == "django.shortcuts" and "render" in names:
        return True
    return any(_last_component_banned(name) for name in names)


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


def find_banned_imports(root: Path = APP) -> list[Violation]:
    """List banned imports in every protected, non-test .py file under root."""
    results: list[Violation] = []
    for path in sorted(Path(root).rglob("*.py")):
        if any(p.startswith(".") or p == "node_modules" for p in path.relative_to(root).parts):
            continue
        if not is_protected(path, root=root):
            continue
        results.extend(_violations_in(path))
    return results
