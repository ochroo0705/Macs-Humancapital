"""Reads the PORTED route list from web/src/lib/ported.ts and turns Django route patterns into sample paths."""

from __future__ import annotations

import re
from pathlib import Path

from retirement_inventory.paths import WEB_SRC

_CONVERTER_INT = re.compile(r"<s?int:\w+>")
_CONVERTER_UUID = re.compile(r"<uuid:\w+>")
_CONVERTER_ANY = re.compile(r"<\w+:\w+>|<\w+>")
_NAMED_GROUP = re.compile(r"\(\?P<[^>]*>[^)]*\)")
_CHAR_CLASS = re.compile(r"\[[^\]]*\][*+?]?")
_DOT_STAR = re.compile(r"\.[*+]\??")
_REGEX_NOISE = re.compile(r"[\^$?*+(){}|]")


def load_ported(ts_file: Path = WEB_SRC / "lib" / "ported.ts") -> list[re.Pattern[str]]:
    """Compile every PORTED regex line in ported.ts, exactly as written in the file."""
    patterns: list[re.Pattern[str]] = []
    for line in ts_file.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not (text.startswith("/^") and text.endswith("/,")):
            continue
        first = text.index("/")
        last = text.rindex("/")
        patterns.append(re.compile(text[first + 1 : last]))
    return patterns


def is_ported(path: str, patterns: list[re.Pattern[str]]) -> bool:
    """True when the path (query string and hash removed) matches a PORTED pattern."""
    pathname = path.split("?", 1)[0].split("#", 1)[0]
    return any(pattern.search(pathname) for pattern in patterns)


def sample_url(pattern: str) -> str:
    """Turn a Django route pattern into one concrete example path that starts with a slash."""
    text = _NAMED_GROUP.sub("x", pattern)
    text = _CONVERTER_INT.sub("1", text)
    text = _CONVERTER_UUID.sub("00000000-0000-0000-0000-000000000000", text)
    text = _CONVERTER_ANY.sub("x", text)
    text = _CHAR_CLASS.sub("x", text)
    text = _DOT_STAR.sub("x", text)
    text = _REGEX_NOISE.sub("", text)
    return "/" + text.lstrip("/")
