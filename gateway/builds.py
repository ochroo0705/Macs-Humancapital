"""Pick the frontend build a tenant should be served.

A build is an immutable folder ``builds/<hash>/`` holding the SPA files and a
``build.json`` manifest written by the frontend build step::

    {"hash": "<str>", "minApiVersion": <int>, "built_at": "<UTC ISO 8601>"}

A folder is only used when its manifest is complete and well typed. Broken or
foreign folders are skipped; this module never raises for them.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

MANIFEST_NAME = "build.json"


def _read_manifest(folder: Path) -> tuple[datetime, str, int] | None:
    """Return ``(built_at, hash, minApiVersion)`` or None if the folder is unusable."""
    try:
        manifest_path = folder / MANIFEST_NAME
        if not manifest_path.is_file():
            return None
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # ValueError covers json.JSONDecodeError and UnicodeDecodeError.
        return None
    if not isinstance(data, dict):
        return None

    build_hash = data.get("hash")
    min_api = data.get("minApiVersion")
    built_at_raw = data.get("built_at")
    # bool is a subclass of int; a JSON true/false is not a valid version.
    if not isinstance(build_hash, str):
        return None
    if not isinstance(min_api, int) or isinstance(min_api, bool):
        return None
    if not isinstance(built_at_raw, str):
        return None
    try:
        built_at = datetime.fromisoformat(built_at_raw)
    except ValueError:
        return None
    if built_at.tzinfo is None:
        built_at = built_at.replace(tzinfo=UTC)
    return built_at, build_hash, min_api


def pick_build(builds_dir: Path, api_version: int) -> Path | None:
    """Return the newest build folder whose ``minApiVersion`` is <= ``api_version``.

    Newest means the latest ``built_at``; ties go to the larger hash string.
    Returns None when ``builds_dir`` is missing or no folder qualifies.
    """
    try:
        entries = list(builds_dir.iterdir())
    except OSError:
        return None

    best: tuple[datetime, str] | None = None
    best_folder: Path | None = None
    for folder in entries:
        try:
            if not folder.is_dir():
                continue
        except OSError:
            continue
        manifest = _read_manifest(folder)
        if manifest is None:
            continue
        built_at, build_hash, min_api = manifest
        if min_api > api_version:
            continue
        key = (built_at, build_hash)
        if best is None or key > best:
            best = key
            best_folder = folder
    return best_folder
