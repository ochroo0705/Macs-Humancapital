"""Finds where a Django route is called from: React/TypeScript paths, Django reverse() names and React hand-offs.

All scanners read the candidate files once (cached in memory), so classifying ~170 routes
does not re-read the tree for each route.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Iterable
from pathlib import Path

from retirement_inventory.coupling import is_protected
from retirement_inventory.paths import APP, FRONT_SERVER, REPO, WEB_SRC, rel
from retirement_inventory.ported import is_ported, load_ported
from retirement_inventory.routes import RouteRow

_WEB_SUFFIXES = (".ts", ".tsx", ".js", ".jsx")
_ASSISTANT = APP / "assistant"
_STATIC_JS = APP / "static" / "js"

# A single path segment: a number, a ${expr} placeholder or any text up to a path or quote character.
_SEGMENT = r"[^/\s\"'`?#]+"
# Anything that may follow a complete route in source text (not a path character).
_END = r"(?![^\s\"'`?#),;$<>{])"
# Start of a route: the slash must not be preceded by a path character (so /api/v1/employees/ does not match).
_START = r"(?<![\w.\-])/"
_TOKEN = re.compile(r"\(\?P<[^>]*>[^)]*\)|<[^>]*>|\[\\s\\S\][*+]?\??|\.[*+]\??|\\.|[\^$?]|.", re.DOTALL)


def _is_web_test(path: Path) -> bool:
    return ".test." in path.name or ".spec." in path.name


def _is_test_path(path: Path) -> bool:
    """Python test and migration files: tests*, test_*, migrations* (any directory or file name)."""
    parts = path.relative_to(REPO).parts
    return any(part.startswith(("tests", "migrations", "test_")) for part in parts)


def _is_assistant_caller_py(path: Path) -> bool:
    """app/assistant .py files that are not views (views*, *_views.py) and not tests."""
    if path.suffix != ".py" or _is_test_path(path):
        return False
    return not (path.name.startswith("views") or path.name.endswith("_views.py"))


def _read_lines(path: Path) -> list[tuple[str, int, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    shown = rel(path)
    return [(shown, number, line) for number, line in enumerate(text.splitlines(), start=1)]


def _files(root: Path, suffixes: tuple[str, ...], keep) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix in suffixes and keep(p))


@functools.cache
def _web_lines() -> tuple[tuple[str, int, str], ...]:
    """Non-test web/src source lines."""
    out: list[tuple[str, int, str]] = []
    for path in _files(WEB_SRC, _WEB_SUFFIXES, lambda p: not _is_web_test(p)):
        out.extend(_read_lines(path))
    return tuple(out)


def _is_front_server_source(path: Path) -> bool:
    return not any(part.startswith("tests") for part in path.relative_to(FRONT_SERVER).parts[:-1])


@functools.cache
def _front_server_lines() -> tuple[tuple[str, int, str], ...]:
    """front_server Python lines, skipping tests/ directories."""
    out: list[tuple[str, int, str]] = []
    for path in _files(FRONT_SERVER, (".py",), _is_front_server_source):
        out.extend(_read_lines(path))
    return tuple(out)


@functools.cache
def _static_js_lines() -> tuple[tuple[str, int, str], ...]:
    """Non-test app/static/js .js lines: old Django JavaScript that may call a route by its literal path."""
    out: list[tuple[str, int, str]] = []
    for path in _files(_STATIC_JS, (".js",), lambda p: not _is_web_test(p)):
        out.extend(_read_lines(path))
    return tuple(out)


@functools.cache
def _reverse_texts() -> tuple[tuple[str, str], ...]:
    """(file, full text) of protected .py files and app/assistant caller .py files, read once."""
    out: list[tuple[str, str]] = []
    paths = _files(APP, (".py",), lambda p: is_protected(p, root=APP))
    paths += _files(_ASSISTANT, (".py",), _is_assistant_caller_py)
    for path in paths:
        out.append((rel(path), path.read_text(encoding="utf-8", errors="replace")))
    return tuple(out)


@functools.cache
def _ported_patterns() -> list[re.Pattern[str]]:
    return load_ported()


def _route_regex_body(pattern: str) -> str:
    """Turn a Django route pattern into a regex body (no leading slash), keeping literal text escaped."""
    parts: list[str] = []
    for match in _TOKEN.finditer(pattern):
        token = match.group(0)
        if token.startswith(("(?P<", "[\\s\\S]", ".")) and token != ".":
            # Named regex group, [\s\S]* or .* / .+: any text within one path.
            parts.append(r"[^\s\"'`?#]*")
        elif token.startswith("<"):
            # Converter such as <int:pk>; <path:...> may span slashes.
            parts.append(r"[^\s\"'`?#]*" if token[1:].startswith("path:") else _SEGMENT)
        elif token in ("^", "$", "?"):
            continue
        elif token.startswith("\\") and len(token) == 2:
            parts.append(re.escape(token[1]))
        else:
            parts.append(re.escape(token))
    return "".join(parts)


def _without_trailing_slash(pattern: str) -> str:
    """The route without its final "/": source text may leave the slash off, so it is matched as optional."""
    return pattern[:-1] if pattern.endswith("/") else pattern


def path_regex(pattern: str) -> re.Pattern[str]:
    """Compile a regex that matches the route in source text, e.g. `/employees/${pk}/save/` or "/employees/12/save"."""
    body = _route_regex_body(_without_trailing_slash(pattern))
    optional_slash = "/?" if pattern.endswith("/") else ""
    return re.compile(_START + body + optional_slash + _END)


def _longest_literal(pattern: str) -> str:
    """The longest run of plain text in a route pattern; a line without it cannot match (cheap pre-check)."""
    best = ""
    current = ""
    for match in _TOKEN.finditer(_without_trailing_slash(pattern)):
        token = match.group(0)
        if token.startswith(("(?P<", "<", "[\\s\\S]", ".")) and token != ".":
            current = ""
        elif token in ("^", "$", "?"):
            continue
        else:
            current += token[1] if token.startswith("\\") and len(token) == 2 else token
        if len(current) > len(best):
            best = current
    return best


def _line_hits(
    lines: tuple[tuple[str, int, str], ...],
    regex: re.Pattern[str],
    literal: str = "",
) -> list[str]:
    hits: list[str] = []
    for file, number, text in lines:
        if literal and literal not in text:
            continue
        if regex.search(text):
            hits.append(f"{file}:{number}")
    return hits


def _static_js_hits(row: RouteRow, lines: Iterable[tuple[str, int, str]]) -> list[str]:
    """Old Django JS lines with a literal path to this route, labelled so the report can tell them from React."""
    regex = path_regex(row.pattern)
    literal = _longest_literal(row.pattern)
    return [f"static-js:{hit}" for hit in _line_hits(tuple(lines), regex, literal)]


def find_path_callers(row: RouteRow) -> list[str]:
    """Lines in non-test web/src and front_server that contain a path to this route, plus old static JS callers."""
    regex = path_regex(row.pattern)
    literal = _longest_literal(row.pattern)
    return (
        _line_hits(_web_lines(), regex, literal)
        + _line_hits(_front_server_lines(), regex, literal)
        + _static_js_hits(row, _static_js_lines())
    )


# Reverse/redirect/reverse_lazy("name") or ("ns:name"), with the name possibly on a later line, or url_name="name".
# The named group is the route name, so the reported line is the line of the name.
_REVERSE_PREFIX = r"(?:(?:reverse|reverse_lazy|redirect)\(\s*|url_name\s*=\s*)[\"'](?:[^\"'\s:]+:)?"


def _reverse_hits(row: RouteRow, sources: Iterable[tuple[str, str]]) -> list[str]:
    """file:line for each place in the (file, text) sources that names this route."""
    if not row.name:
        return []
    regex = re.compile(_REVERSE_PREFIX + r"(?P<name>" + re.escape(row.name) + r")[\"']")
    hits: list[str] = []
    for file, text in sources:
        if row.name not in text:
            continue
        for match in regex.finditer(text):
            line = text.count("\n", 0, match.start("name")) + 1
            hits.append(f"{file}:{line}")
    return hits


def find_reverse_callers(row: RouteRow) -> list[str]:
    """Places in protected and assistant Python files that reverse, redirect to or name this route."""
    return _reverse_hits(row, _reverse_texts())


_LEGACY_CALL = re.compile(r"openLegacy|legacyOrigin|legacy\(|window\.location\.(href|assign)")
_ANCHOR_HREF = re.compile(r"<a\s[^>]*?href=[\"'](/[^\"']*)[\"']")


def find_handoffs() -> list[str]:
    """Lines in non-test web/src that send the user to the old Django UI."""
    patterns = _ported_patterns()
    hits: list[str] = []
    for file, number, text in _web_lines():
        if _LEGACY_CALL.search(text):
            hits.append(f"{file}:{number}")
            continue
        for match in _ANCHOR_HREF.finditer(text):
            if not is_ported(match.group(1), patterns):
                hits.append(f"{file}:{number}")
                break
    return hits
