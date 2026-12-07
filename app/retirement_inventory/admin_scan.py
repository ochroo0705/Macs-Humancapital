"""Inventory of the Django admin: which registered models the React admin panel covers, which ModelAdmin classes
override the rights hooks, and which project files still reach into the Django admin."""

from __future__ import annotations

import inspect
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from retirement_inventory.paths import APP, rel

# The rights hooks a ModelAdmin can override (adminpanel.rights asks these), plus the queryset.
_OVERRIDE_NAMES: tuple[str, ...] = (
    "has_module_permission",
    "has_add_permission",
    "has_change_permission",
    "has_delete_permission",
    "has_view_permission",
    "get_queryset",
)

_ADMIN_REF = re.compile(
    r"reverse(?:_lazy)?\(\s*[\"']admin:"  # reverse("admin:...") and reverse_lazy("admin:...")
    r"|url_name\s*=\s*[\"']admin:"  # url_name="admin:..."
    r"|admin\.site"  # admin.site._registry and the like
    r"|django\.contrib\.admin"  # imports and the INSTALLED_APPS entry
    r"|from django\.contrib import admin\b"
)
_SETTINGS_ADMIN = re.compile(r"UNFOLD|unfold|django\.contrib\.admin|reverse(?:_lazy)?\(\s*[\"']admin:")
_LOGENTRY = re.compile(r"LogEntry|django\.contrib\.admin\.models")


@dataclass(frozen=True)
class AdminRow:
    """One model registered with the Django admin. `covered_by` lists the slugs of the React screens (SPECS, BESPOKE,
    REVIEW) for this model, without repeats. `overrides` lists, as "method @ file:line", each rights hook or
    get_queryset defined in a project ModelAdmin class or in a project base class it inherits from."""

    model: str
    admin_class: str
    module: str
    covered_by: tuple[str, ...]
    overrides: tuple[str, ...]


def collect_admin() -> list[AdminRow]:
    """One row per model in admin.site._registry, in registration order."""
    from django.apps import apps

    if not apps.is_installed("django.contrib.admin"):
        return []  # removed in P4: nothing left to scan
    from django.contrib import admin

    from adminpanel.registry import BESPOKE, REVIEW, SPECS

    admin.autodiscover()
    specs = [*SPECS.values(), *BESPOKE.values(), *REVIEW.values()]
    rows: list[AdminRow] = []
    for model, model_admin in admin.site._registry.items():
        covered: list[str] = []
        for spec in specs:
            if spec.model is model and spec.slug not in covered:
                covered.append(spec.slug)
        admin_cls = type(model_admin)
        rows.append(
            AdminRow(
                model=f"{model._meta.app_label}.{model.__name__}",
                admin_class=admin_cls.__name__,
                module=admin_cls.__module__,
                covered_by=tuple(covered),
                overrides=tuple(_overrides(admin_cls)),
            )
        )
    return rows


def _overrides(admin_cls: type) -> Iterator[str]:
    """Rights hooks defined in project classes along the ModelAdmin's MRO (the class itself first). Django and
    django-unfold base classes are skipped: their defaults are not decisions the project made."""
    for cls in admin_cls.__mro__:
        try:
            source_file = Path(inspect.getfile(cls)).resolve()
        except (TypeError, OSError):
            continue
        if not source_file.is_relative_to(APP.resolve()):
            continue
        for name in _OVERRIDE_NAMES:
            func = vars(cls).get(name)
            if func is None:
                continue
            yield f"{name} @ {rel(source_file)}:{_line_of(func)}"


def _line_of(func: object) -> int | str:
    try:
        return int(inspect.getsourcelines(func)[1])  # type: ignore[arg-type]
    except (OSError, TypeError):
        return "?"


def _project_py_files() -> Iterator[Path]:
    """Every .py file of the project, except the inventory package itself."""
    own = APP / "retirement_inventory"
    for path in sorted(APP.rglob("*.py")):
        if path.is_relative_to(own):
            continue
        yield path


def _is_test(path: Path) -> bool:
    name = path.name
    return (
        name.startswith("test_") or name.startswith("tests") or any(part == "tests" for part in path.parts)
    )


def _is_migration(path: Path) -> bool:
    return any(part.startswith("migrations") for part in path.parts)


def _matching_lines(path: Path, pattern: re.Pattern[str]) -> Iterator[str]:
    text = path.read_text(encoding="utf-8")
    for number, line in enumerate(text.splitlines(), start=1):
        if pattern.search(line):
            yield f"{rel(path)}:{number}: {line.strip()}"


def find_admin_refs() -> list[str]:
    """Lines outside admin.py and tests that still reach into the Django admin ("file:line: text"), plus the
    admin-related lines of config/settings.py."""
    found: list[str] = []
    for path in _project_py_files():
        if path.name == "admin.py" or _is_test(path):
            continue
        if path == APP / "config" / "settings.py":
            found.extend(_matching_lines(path, _SETTINGS_ADMIN))
            continue
        found.extend(_matching_lines(path, _ADMIN_REF))
    return found


def find_logentry_users() -> list[str]:
    """Lines outside tests and migrations that write or read Django's admin log ("file:line: text")."""
    found: list[str] = []
    for path in _project_py_files():
        if _is_test(path) or _is_migration(path):
            continue
        found.extend(_matching_lines(path, _LOGENTRY))
    return found
