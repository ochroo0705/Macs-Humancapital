"""Find every file under app/static and where it is referenced.

A file is "referenced" by:
- templates that contain {% static 'path' %} (single or double quotes);
- lines of app/config/settings.py that contain the path (UNFOLD SCRIPTS/STYLES);
- files under web/src or web/index.html that contain the path.

Matching uses boundaries, so "js/a.js" does not match "js/a.js.map" or "xjs/a.js".
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from pathlib import Path

from retirement_inventory.paths import APP, WEB_SRC, rel

_STATIC_TAG = re.compile(r"\{%\s*static\s+(['\"])(.+?)\1(?:\s+as\s+\w+)?\s*%\}")
_TEXT_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".html", ".css", ".json", ".py", ".md", ".txt"}
# Static files whose own text can name other static files (relative to their folder).
_STATIC_TEXT_SUFFIXES = (".css", ".js", ".mjs")
# url(../x.woff2), url("x"), import ... from "./x.js" (and import("./x.js")), new URL("./x", base).
_CSS_URL = re.compile(r"""url\(\s*(['"]?)([^'")\s]+)\1\s*\)""")
_MODULE_REF = re.compile(r"""\b(?:from|import)\s*\(?\s*(['"])(\.{1,2}/[^'"\n]+)\1""")
_NEW_URL = re.compile(r"""new\s+URL\(\s*(['"])([^'"\n]+)\1""")


@dataclass(frozen=True)
class StaticRow:
    path: str
    kind: str
    template_refs: tuple[str, ...]
    settings_refs: tuple[str, ...]
    web_refs: tuple[str, ...]
    static_refs: tuple[str, ...]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _is_test_static(path: Path, base: Path) -> bool:
    parts = path.relative_to(base).parts
    return ".test." in path.name or ".spec." in path.name or any(p.startswith("tests") or p == "__tests__" for p in parts)


def _static_targets(text: str, folder: str) -> set[str]:
    """Static-relative paths that the text names, resolved against the referencing file's folder."""
    raw: list[str] = []
    raw.extend(match.group(2) for match in _CSS_URL.finditer(text))
    raw.extend(match.group(2) for match in _MODULE_REF.finditer(text))
    raw.extend(match.group(2) for match in _NEW_URL.finditer(text))
    targets: set[str] = set()
    for ref in raw:
        path = ref.split("?", 1)[0].split("#", 1)[0]
        if not path or path.startswith("/"):
            continue
        resolved = posixpath.normpath(posixpath.join(folder, path))
        if not resolved.startswith(".."):
            targets.add(resolved)
    return targets


def _in_node_modules(path: Path, base: Path) -> bool:
    return "node_modules" in path.relative_to(base).parts


def _path_pattern(static_path: str) -> re.Pattern[str]:
    # Not preceded by a path character (a "/" before is fine: "/static/js/a.js"),
    # not followed by a path character or a ".ext" (so "js/a.js" misses "js/a.js.map").
    return re.compile(
        r"(?<![A-Za-z0-9_.\-])" + re.escape(static_path) + r"(?![A-Za-z0-9_\-]|\.[A-Za-z0-9])"
    )


def _template_files(root: Path) -> list[Path]:
    return sorted(
        p
        for p in root.rglob("*.html")
        if p.is_file() and "templates" in p.relative_to(root).parts and not _in_node_modules(p, root)
    )


def _web_files(web_src: Path) -> list[Path]:
    files: list[Path] = []
    if web_src.is_dir():
        files.extend(
            p
            for p in web_src.rglob("*")
            if p.is_file() and p.suffix in _TEXT_SUFFIXES and not _in_node_modules(p, web_src)
        )
    index = web_src.parent / "index.html"
    if index.is_file():
        files.append(index)
    return sorted(files)


def collect_static(root: Path = APP, web_src: Path = WEB_SRC) -> list[StaticRow]:
    """Return one row per file under root/static, skipping node_modules."""
    static_dir = root / "static"
    if not static_dir.is_dir():
        return []

    static_files = sorted(
        p for p in static_dir.rglob("*") if p.is_file() and not _in_node_modules(p, static_dir)
    )
    static_paths = [p.relative_to(static_dir).as_posix() for p in static_files]

    # Templates: {% static 'x' %} tag targets, keyed by the static path they name.
    tag_refs: dict[str, list[str]] = {}
    for template in _template_files(root):
        for _quote, target in _STATIC_TAG.findall(_read(template)):
            tag_refs.setdefault(target, [])
            if rel(template) not in tag_refs[target]:
                tag_refs[target].append(rel(template))

    settings_file = root / "config" / "settings.py"
    settings_lines = _read(settings_file).splitlines() if settings_file.is_file() else []

    web_texts = [(rel(p), _read(p)) for p in _web_files(web_src)]

    # Static files named by other static text files: static-relative path -> referencing files.
    static_set = set(static_paths)
    static_ref_map: dict[str, set[str]] = {}
    for source in static_files:
        if source.suffix not in _STATIC_TEXT_SUFFIXES or _is_test_static(source, static_dir):
            continue
        own = source.relative_to(static_dir).as_posix()
        for target in _static_targets(_read(source), posixpath.dirname(own)):
            if target in static_set and target != own:
                static_ref_map.setdefault(target, set()).add(rel(source))

    rows: list[StaticRow] = []
    for static_path in static_paths:
        pattern = _path_pattern(static_path)

        settings_refs = tuple(
            f"{rel(settings_file)}:{number}"
            for number, line in enumerate(settings_lines, start=1)
            if pattern.search(line)
        )
        web_refs = tuple(name for name, text in web_texts if pattern.search(text))
        rows.append(
            StaticRow(
                path=static_path,
                kind=Path(static_path).suffix[1:],
                template_refs=tuple(tag_refs.get(static_path, [])),
                settings_refs=settings_refs,
                web_refs=web_refs,
                static_refs=tuple(sorted(static_ref_map.get(static_path, ()))),
            )
        )
    return rows
