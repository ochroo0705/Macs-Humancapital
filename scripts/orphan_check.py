"""Throw-away orphan scan for the Django UI retirement (P5, Task 2 step 5).

Usage: .venv/Scripts/python.exe scripts/orphan_check.py <app>

Prints one line per thing that only the app's own Django-UI code references:

    template     app/<app>/templates/...html   (or app/templates for "root")
    static       app/static/...                 (file referenced by no live code)
    templatetag  app/<app>/templatetags/x.py    (library loaded or imported by no live code)
    form         app/<app>/forms*.py:<Class>    (form class used by no live code)

"Live code" means non-test Python outside the app's own view modules (views*.py,
*_views.py, urls*.py), plus templates that are not themselves orphans (fixpoint).
Test code never counts as a reference. Prints nothing when there are no orphans.
Exit code is always 0. Stdlib only, no Django import.
"""

from __future__ import annotations

import ast
import fnmatch
import os
import re
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path

PRUNE_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    "coverage",
    ".history",
    ".superpowers",
    ".claude",
    ".impeccable",
}
PY_SOURCE_DIRS = ("app", "front_server", "gateway", "scripts", "migration", "deploy")
TEXT_SOURCE_DIRS = ("web", "front_server")
TEXT_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".html", ".css", ".json", ".py", ".vue", ".svelte"}
VIEW_PATTERNS = ("views*.py", "*_views.py", "urls*.py")
LOAD_RE = re.compile(r"\{%-?\s*load\s+(.*?)\s*-?%\}")


@dataclass(frozen=True)
class Source:
    path: Path
    text: str
    is_test: bool
    is_view: bool


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _files(base: Path, suffixes: set[str] | None = None) -> list[Path]:
    if not base.is_dir():
        return []
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in PRUNE_DIRS]
        for name in filenames:
            path = Path(dirpath) / name
            if suffixes is None or path.suffix in suffixes:
                found.append(path)
    return sorted(found)


def _is_test(path: Path, root: Path) -> bool:
    parts = path.relative_to(root).parts
    if any(part == "tests" or part.startswith("tests_") for part in parts[:-1]):
        return True
    name = path.name
    return name.startswith(("test_", "tests_")) or name in ("tests.py", "conftest.py")


def _is_view_module(path: Path, app_dir: Path | None) -> bool:
    if app_dir is None or app_dir not in path.parents:
        return False
    return any(fnmatch.fnmatch(path.name, pattern) for pattern in VIEW_PATTERNS)


def _quoted(name: str) -> re.Pattern[str]:
    return re.compile(r"""["']""" + re.escape(name) + r"""["']""")


def _parse(text: str) -> ast.Module:
    """ast.parse without SyntaxWarning noise from old source files (e.g. '\\h' in strings)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ast.parse(text)


def _names_in(text: str) -> set[str]:
    """Every name a Python file could use to reach a class: names, attributes, imports, strings."""
    try:
        tree = _parse(text)
    except SyntaxError:
        return set(re.findall(r"\w+", text))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.alias):
            names.update(node.name.split("."))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            names.update(re.findall(r"\w+", node.value))
    return names


def _imports_templatetag(text: str, stem: str) -> bool:
    try:
        tree = _parse(text)
    except SyntaxError:
        return re.search(r"templatetags\W+" + re.escape(stem) + r"\b", text) is not None
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [(alias.name, []) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules = [(node.module, [alias.name for alias in node.names])]
        else:
            continue
        for module, imported in modules:
            parts = module.split(".")
            if "templatetags" not in parts:
                continue
            index = parts.index("templatetags")
            if index + 1 < len(parts) and parts[index + 1] == stem:
                return True
            if index == len(parts) - 1 and stem in imported:
                return True
    return False


def find_orphans(root: Path, app: str) -> list[tuple[str, str]]:
    root = Path(root).resolve()
    app_root = root / "app"
    is_root = app == "root"
    app_dir = None if is_root else app_root / app
    tpl_dir = app_root / "templates" if is_root else app_dir / "templates"  # type: ignore[operator]

    # This app's own templates, by name relative to their templates dir.
    candidates: dict[str, Path] = {}
    for path in _files(tpl_dir, {".html"}):
        candidates[path.relative_to(tpl_dir).as_posix()] = path
    candidate_name_by_path = {path: name for name, path in candidates.items()}

    sources: list[Source] = []
    for directory in PY_SOURCE_DIRS:
        for path in _files(root / directory, {".py"}):
            sources.append(
                Source(path, _read(path), _is_test(path, root), _is_view_module(path, app_dir))
            )
    live_python = [s for s in sources if not s.is_test and not s.is_view]
    html = [(path, _read(path)) for path in _files(app_root, {".html"})]

    # Templates: start from names no live Python mentions, then drop any name that a
    # template outside the orphan set mentions, until nothing changes.
    orphan: set[str] = set()
    for name in candidates:
        pattern = _quoted(name)
        if not any(pattern.search(s.text) for s in live_python):
            orphan.add(name)
    changed = True
    while changed:
        changed = False
        for name in sorted(orphan):
            pattern = _quoted(name)
            for path, text in html:
                if path == candidates[name]:
                    continue
                if candidate_name_by_path.get(path) in orphan:
                    continue
                if pattern.search(text):
                    orphan.discard(name)
                    changed = True
                    break
    orphan_paths = {candidates[name] for name in orphan}
    live_html = [text for path, text in html if path not in orphan_paths]
    out: list[tuple[str, str]] = []
    for name in sorted(orphan):
        out.append(("template", candidates[name].relative_to(root).as_posix()))

    # Static files: referenced by no live template, no live Python, no web/ or front_server/ text.
    # Tests count here: a Python test that opens a .js/.mjs file is a real user of it.
    # A file is also used when its bare name is quoted in Python (tests often build paths from parts).
    static_dir = app_root / "static"
    static_sources: list[tuple[Path, str]] = [(s.path, s.text) for s in sources if not s.is_view]
    static_sources += [(path, text) for path, text in html if path not in orphan_paths]
    for directory in TEXT_SOURCE_DIRS:
        for path in _files(root / directory, TEXT_SUFFIXES):
            static_sources.append((path, _read(path)))
    for path in _files(static_dir, {".css", ".js"}):
        static_sources.append((path, _read(path)))
    for path in _files(static_dir):
        rel = path.relative_to(static_dir).as_posix()
        rel_pattern = re.compile(r"(?<![\w.-])" + re.escape(rel) + r"(?![\w-])")
        name_pattern = _quoted(path.name)
        hits = [text for other, text in static_sources if other != path and path.name in text]
        live = any(rel_pattern.search(text) or name_pattern.search(text) for text in hits)
        # Reported only when an orphan template of this run still names it: files nobody names are not this app's.
        used_by_orphan = any(
            rel_pattern.search(text) or name_pattern.search(text) for path_, text in html if path_ in orphan_paths
        )
        if used_by_orphan and not live:
            out.append(("static", path.relative_to(root).as_posix()))

    if app_dir is None:
        return out

    # Template tags: loaded by no live template and imported by no non-test Python.
    templatetag_dir = app_dir / "templatetags"
    loaded_live: set[str] = set()
    for path, text in html:
        if path in orphan_paths:
            continue
        for match in LOAD_RE.finditer(text):
            tokens = match.group(1).split()
            if "from" in tokens:
                index = tokens.index("from")
                loaded_live.update(tokens[index + 1 : index + 2])
            else:
                loaded_live.update(tokens)
    non_test = [s for s in sources if not s.is_test]
    for path in _files(templatetag_dir, {".py"}):
        if path.name == "__init__.py":
            continue
        stem = path.stem
        if stem in loaded_live:
            continue
        if any(_imports_templatetag(s.text, stem) for s in non_test):
            continue
        out.append(("templatetag", path.relative_to(root).as_posix()))

    # Forms: class names used by no live Python (views excluded) and no live template.
    used_names: set[str] = set()
    for s in live_python:
        used_names |= _names_in(s.text)
    live_html_text = "\n".join(live_html)
    form_files = [app_dir / "forms.py", *sorted(app_dir.glob("forms_*.py"))]
    for form_path in form_files:
        if not form_path.is_file():
            continue
        try:
            tree = _parse(_read(form_path))
        except SyntaxError:
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            name = node.name
            if name in used_names:
                continue
            if re.search(r"\b" + re.escape(name) + r"\b", live_html_text):
                continue
            out.append(("form", f"{form_path.relative_to(root).as_posix()}:{name}"))
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: orphan_check.py <app>", file=sys.stderr)
        return 0
    root = Path(__file__).resolve().parent.parent
    for kind, value in find_orphans(root, args[0]):
        print(f"{kind} {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
