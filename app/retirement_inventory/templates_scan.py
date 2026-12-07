"""Scan Django templates: their names, kinds, who extends or includes them, who renders them from Python,
and the includes whose target is a variable (which cannot be resolved statically)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .paths import APP, rel

SKIP_PARTS = frozenset({"__pycache__", ".mypy_cache", "node_modules"})
ERROR_NAMES = frozenset({"403.html", "404.html", "500.html"})

# {% extends "x" %} and {% include 'x' %}, with either quote style; group 2 is the quoted template name.
EXTENDS_INCLUDE = re.compile(r"\{%\s*(?:extends|include)\s+([\"'])(.+?)\1")
# {% include var %} or {% extends var %}: the target is not a quoted string.
DYNAMIC_INCLUDE = re.compile(r"\{%\s*(?:extends|include)\s+(?![\"'])")
# Python calls that render a template outside a view module.
RENDER_CALL = re.compile(r"\b(?:render_to_string|get_template|TemplateResponse)\(|\brender\(request")
# A template name built at run time: an f-string or a "dir/" + name concatenation. Group 2 is the literal prefix.
_FSTRING_PREFIX = re.compile(r"""\bf(["'])([^"'\n{}]*)\{""")
_CONCAT_PREFIX = re.compile(r"""(["'])([^"'\n{}]*)\1\s*\+""")
# Django's LoginView, LogoutView and PasswordChangeView render these names by default.
_DJANGO_DEFAULT_PREFIX = "registration/"


@dataclass(frozen=True)
class TemplateRow:
    name: str
    file: str
    app: str
    kind: str
    py_refs: tuple[str, ...]
    template_refs: tuple[str, ...]
    dynamic_refs: tuple[str, ...]


@dataclass(frozen=True)
class RenderCall:
    file: str
    line: int
    call: str


def _skipped(relparts: tuple[str, ...]) -> bool:
    return any(part in SKIP_PARTS for part in relparts)


def _is_test_py(relparts: tuple[str, ...]) -> bool:
    name = relparts[-1]
    if name.startswith(("test_", "tests")):
        return True
    return any(part == "test" or part.startswith("tests") for part in relparts[:-1])


def _is_view_module(relparts: tuple[str, ...]) -> bool:
    name = relparts[-1]
    return name.startswith("views") or name.endswith("_views.py")


def _template_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*.html")):
        relparts = path.relative_to(root).parts
        if _skipped(relparts) or "templates" not in relparts[:-1]:
            continue
        files.append(path)
    return files


def _template_name_and_app(path: Path, root: Path) -> tuple[str, str]:
    relparts = path.relative_to(root).parts
    index = relparts.index("templates")
    name = "/".join(relparts[index + 1 :])
    # A templates/ folder directly under the scanned root has no app directory above it.
    app = relparts[index - 1] if index > 0 else "root"
    return name, app


def _kind(name: str) -> str:
    if name in ERROR_NAMES:
        return "error"
    if name.startswith("admin/"):
        return "admin"
    if Path(name).name.startswith("_"):
        return "partial"
    return "page"


def _python_files(root: Path, *, views: bool) -> dict[Path, str]:
    """Non-test .py files under root with their text. views=False drops view modules."""
    texts: dict[Path, str] = {}
    for path in sorted(root.rglob("*.py")):
        relparts = path.relative_to(root).parts
        if _skipped(relparts) or _is_test_py(relparts):
            continue
        if not views and _is_view_module(relparts):
            continue
        texts[path] = path.read_text(encoding="utf-8", errors="replace")
    return texts


def _dynamic_prefixes(text: str) -> set[str]:
    """Literal directory prefixes (containing "/") that a Python file builds template names from."""
    prefixes: set[str] = set()
    for pattern in (_FSTRING_PREFIX, _CONCAT_PREFIX):
        for match in pattern.finditer(text):
            if "/" in match.group(2):
                prefixes.add(match.group(2))
    return prefixes


def _dynamic_refs(name: str, prefixes: dict[str, set[str]]) -> tuple[str, ...]:
    refs = [file for file, found in prefixes.items() if any(name.startswith(p) for p in found)]
    if name.startswith(_DJANGO_DEFAULT_PREFIX):
        refs.append("django-default")
    return tuple(refs)


def collect_templates(root: Path = APP) -> list[TemplateRow]:
    files = _template_files(root)
    texts = {path: path.read_text(encoding="utf-8", errors="replace") for path in files}
    names = {path: _template_name_and_app(path, root) for path in files}
    python = _python_files(root, views=True)
    # Python file (repo-relative) -> directory prefixes of the template names it builds at run time.
    prefixes = {rel(py_path): _dynamic_prefixes(text) for py_path, text in python.items()}
    prefixes = {file: found for file, found in prefixes.items() if found}

    # target template name -> names of the templates that extend or include it
    referenced_by: dict[str, set[str]] = {}
    for path in files:
        for _quote, target in EXTENDS_INCLUDE.findall(texts[path]):
            referenced_by.setdefault(target, set()).add(names[path][0])

    rows: list[TemplateRow] = []
    for path in files:
        name, app = names[path]
        quoted = (f'"{name}"', f"'{name}'")
        py_refs = tuple(
            rel(py_path) for py_path, text in python.items() if any(q in text for q in quoted)
        )
        rows.append(
            TemplateRow(
                name=name,
                file=rel(path),
                app=app,
                kind=_kind(name),
                py_refs=py_refs,
                template_refs=tuple(sorted(referenced_by.get(name, ()))),
                dynamic_refs=_dynamic_refs(name, prefixes),
            )
        )
    return rows


def find_render_calls(root: Path = APP) -> list[RenderCall]:
    calls: list[RenderCall] = []
    for path, text in _python_files(root, views=False).items():
        for lineno, line in enumerate(text.splitlines(), start=1):
            for match in RENDER_CALL.finditer(line):
                calls.append(RenderCall(file=rel(path), line=lineno, call=match.group(0)))
    return calls


def find_dynamic_includes(root: Path = APP) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    for path in _template_files(root):
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if DYNAMIC_INCLUDE.search(line):
                found.append((rel(path), lineno))
    return found
