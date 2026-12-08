"""Guards for the Django UI retirement (P5): no live backend code builds a Django URL or imports a Django view module.

The Django views are deleted stage by stage. Any live module that still calls reverse()/redirect() or imports a view
module would break at start-up or send the user to a deleted page, so this test walks the app's source and names them.
"""

import ast
from pathlib import Path

from employees.services.palette_rows import open_target

from config import paths

APP_ROOT = Path(__file__).resolve().parents[1]

URL_CALLS = {"reverse", "reverse_lazy", "redirect", "resolve_url"}

# A module whose last dotted name is one of these (or starts with "views_") is a Django view module.
VIEW_NAMES = {"views", "ws_views", "saved_views", "selection_views"}
# Modules that share a view-module name but hold services, or the database-view module, not Django views.
NOT_VIEW_MODULES = {"hr_sql.views", "assistant.areas.saved_views", "reports.services.saved_views"}

# Top-level packages of the app (every directory under app/ that is a Python package).
APP_PACKAGES = {p.name for p in APP_ROOT.iterdir() if p.is_dir() and (p / "__init__.py").exists()}

EXCLUDED_DIRS = {
    "tests",
    "migrations",
    "migrations_fb",
    "templates",
    "retirement_inventory",
    "tests_guard",
    "management",
}

POPUP_KEYS = ["leave_add", "leave_request", "vacancy_add", "event", "order_detail"]


def _is_excluded(path: Path) -> bool:
    rel = path.relative_to(APP_ROOT)
    for part in rel.parts[:-1]:
        if part in EXCLUDED_DIRS or part.startswith("tests") or part.startswith("migrations"):
            return True
    name = path.name
    if name.startswith("tests") or name.startswith("test_") or name == "conftest.py":
        return True
    if name.startswith("urls") or name == "urls.py":
        return True  # route tables go with their views in each stage; the producers are what this guards
    if name.startswith("views") or name in {"ws_views.py", "saved_views.py", "selection_views.py"}:
        return True
    return False


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(APP_ROOT).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _absolute_from_module(path: Path, node: ast.ImportFrom) -> str:
    """The dotted name a `from ... import` names, with relative levels resolved against the file's package."""
    if node.level == 0:
        return node.module or ""
    package = _module_name(path).split(".")
    if path.name != "__init__.py":
        package = package[:-1]
    base = package[: len(package) - (node.level - 1)]
    return ".".join([*base, *([node.module] if node.module else [])])


def _is_module(dotted: str) -> bool:
    """Whether a dotted name is a module file or package inside app/ (an imported function is not)."""
    parts = dotted.split(".")
    base = APP_ROOT.joinpath(*parts)
    return base.with_suffix(".py").is_file() or (base / "__init__.py").is_file()


def _is_view_module(dotted: str) -> bool:
    if dotted.split(".")[0] not in APP_PACKAGES or dotted in NOT_VIEW_MODULES or not _is_module(dotted):
        return False
    last = dotted.split(".")[-1]
    return last in VIEW_NAMES or last.startswith("views_")


def _view_imports(path: Path, tree: ast.AST) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = _absolute_from_module(path, node)
            names = [base] + [f"{base}.{alias.name}" for alias in node.names if base]
        found.extend(f"{name} (import)" for name in names if name and _is_view_module(name))
    return found


def _url_calls(tree: ast.AST) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
        if name in URL_CALLS:
            found.append(f"{name}() at line {node.lineno}")
    return found


def _producers() -> dict[str, list[str]]:
    problems: dict[str, list[str]] = {}
    for path in sorted(APP_ROOT.rglob("*.py")):
        if _is_excluded(path):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        hits = _url_calls(tree) + _view_imports(path, tree)
        if hits:
            problems[str(path.relative_to(APP_ROOT)).replace("\\", "/")] = hits
    return problems


def test_no_django_paths_in_producers():
    problems = _producers()
    assert problems == {}, "Live code still builds Django URLs or imports view modules:\n" + "\n".join(
        f"  {file}: {', '.join(hits)}" for file, hits in problems.items()
    )


def test_popup_paths_round_trip():
    for key in POPUP_KEYS:
        target = open_target(paths.popup(key, employee="7"), True)
        assert target.kind == "popup"
        assert target.popup == key
        # A leave request and a vacancy add carry no employee (their pop-ups do not take one).
        if key in ("leave_request", "vacancy_add"):
            assert target.employee is None
        else:
            assert target.employee == 7


def test_popup_params_survive():
    target = open_target(paths.popup("order_detail", employee="7", order="31"), True)
    assert (target.popup, target.employee, target.order) == ("order_detail", 7, 31)
    target = open_target(paths.popup("event", employee="7", event_type="contract"), True)
    assert (target.popup, target.employee, target.event_type) == ("event", 7, "contract")
    target = open_target(paths.popup("leave_add", employee="7", type="annual", start="2026-12-08"), True)
    assert (target.popup, target.employee) == ("leave_add", 7)
