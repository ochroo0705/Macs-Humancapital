"""Finds translation msgids that are used only by templates or admin.py files."""

from __future__ import annotations

import re
from pathlib import Path

from retirement_inventory.paths import APP, rel

_DEFAULT_PO = APP / "locale" / "mn" / "LC_MESSAGES" / "django.po"
_SCAN_SUFFIXES = {".py", ".html"}
_SKIP_DIRS = {"locale", "node_modules", "migrations"}

_REF_LINE = re.compile(r"^#:\s*(.*)$")
_LINE_SUFFIX = re.compile(r":\d+$")
_QUOTED = re.compile(r'^"(.*)"$')


def _unescape(text: str) -> str:
    return text.replace(r"\"", '"').replace(r"\n", "\n").replace(r"\\", "\\")


def _ref_paths(ref_text: str) -> list[str]:
    """Split a '#:' line into repo-relative paths, dropping the ':line' suffix."""
    paths: list[str] = []
    for token in ref_text.split():
        paths.append(_LINE_SUFFIX.sub("", token).replace("\\", "/"))
    return paths


def _is_template_or_admin(ref: str) -> bool:
    parts = ref.split("/")
    return "templates" in parts[:-1] or ref == "admin.py" or ref.endswith("/admin.py")


def _parse_entries(text: str) -> list[tuple[str, list[str]]]:
    """Return (msgid, reference paths) for each entry, in file order."""
    entries: list[tuple[str, list[str]]] = []
    refs: list[str] = []
    msgid_parts: list[str] | None = None
    in_msgid = False

    def flush() -> None:
        nonlocal refs, msgid_parts, in_msgid
        if msgid_parts is not None:
            entries.append(("".join(msgid_parts), refs))
        refs = []
        msgid_parts = None
        in_msgid = False

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue
        ref = _REF_LINE.match(line)
        if ref:
            if msgid_parts is not None:
                flush()
            refs.extend(_ref_paths(ref.group(1)))
            continue
        if line.startswith("msgid "):
            if msgid_parts is not None:
                flush()
            msgid_parts = []
            in_msgid = True
            quoted = _QUOTED.match(line[len("msgid ") :].strip())
            if quoted:
                msgid_parts.append(_unescape(quoted.group(1)))
            continue
        if line.startswith("msgstr") or line.startswith("msgctxt") or line.startswith("#"):
            in_msgid = False
            continue
        if in_msgid and msgid_parts is not None:
            quoted = _QUOTED.match(line)
            if quoted:
                msgid_parts.append(_unescape(quoted.group(1)))
    flush()
    return entries


def template_only_msgids(po: Path = APP / "locale" / "mn" / "LC_MESSAGES" / "django.po") -> list[str]:
    """Return msgids with at least one '#:' reference where every reference is a template or admin.py."""
    text = po.read_text(encoding="utf-8")
    result: list[str] = []
    for msgid, refs in _parse_entries(text):
        if refs and all(_is_template_or_admin(ref) for ref in refs):
            result.append(msgid)
    return result


def _scannable(path: Path, root: Path) -> bool:
    """True for .py/.html files under root that are not locale, migration, node_modules or test code."""
    if path.suffix not in _SCAN_SUFFIXES:
        return False
    parts = path.relative_to(root).parts
    for part in parts[:-1]:
        if part in _SKIP_DIRS or part.startswith("tests") or part == "test":
            return False
    name = parts[-1]
    return not (name.startswith("test_") or name.startswith("tests") or name.endswith("_test.py"))


def _msgid_list(po: Path) -> list[str]:
    """Non-empty msgids of a .po file, deduplicated, in file order."""
    seen: dict[str, None] = {}
    for msgid, _refs in _parse_entries(po.read_text(encoding="utf-8")):
        if msgid:
            seen.setdefault(msgid, None)
    return list(seen)


def msgid_uses(po: Path = _DEFAULT_PO, root: Path = APP) -> dict[str, list[str]]:
    """Map each msgid to the repo-relative files under root whose text contains it.

    Works without '#:' reference lines. Plain substring search over .py and .html files;
    locale/, node_modules, migrations and test code are skipped. Msgids with no use map to [].
    """
    msgids = _msgid_list(po)
    uses: dict[str, list[str]] = {msgid: [] for msgid in msgids}
    escaped = {msgid: msgid.replace('"', '\\"') for msgid in msgids}
    files = sorted(p for p in root.rglob("*") if p.is_file() and _scannable(p, root))
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        ref = rel(path)
        for msgid in msgids:
            if msgid in text or escaped[msgid] in text:
                uses[msgid].append(ref)
    return uses


def template_or_admin_only(uses: dict[str, list[str]]) -> list[str]:
    """Msgids with at least one use where every use is a template or an admin.py file."""
    return [
        msgid
        for msgid, paths in uses.items()
        if paths and all(_is_template_or_admin(path) for path in paths)
    ]


def unused_msgids(uses: dict[str, list[str]]) -> list[str]:
    """Msgids with no use anywhere in the scanned source."""
    return [msgid for msgid, paths in uses.items() if not paths]
