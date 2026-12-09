from __future__ import annotations

import json
from pathlib import Path

import pytest

from gateway.builds import pick_build


def _make_build(
    builds_dir: Path,
    name: str,
    *,
    min_api: int = 1,
    built_at: str = "2026-12-03T10:00:00.000Z",
    hash_value: str | None = None,
) -> Path:
    folder = builds_dir / name
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {
        "hash": hash_value if hash_value is not None else name,
        "minApiVersion": min_api,
        "built_at": built_at,
    }
    (folder / "build.json").write_text(json.dumps(manifest), encoding="utf-8")
    (folder / "index.html").write_text("<html></html>", encoding="utf-8")
    return folder


def test_pick_newest_compatible(tmp_path: Path) -> None:
    builds = tmp_path / "builds"
    _make_build(builds, "old", min_api=1, built_at="2026-12-01T10:00:00.000Z")
    _make_build(builds, "too_new_api", min_api=5, built_at="2026-12-03T12:00:00.000Z")
    _make_build(builds, "newer_ok", min_api=2, built_at="2026-12-02T10:00:00.000Z")

    picked = pick_build(builds, api_version=3)

    assert picked == builds / "newer_ok"
    assert picked != builds / "too_new_api"


def test_pick_none_when_all_too_new(tmp_path: Path) -> None:
    builds = tmp_path / "builds"
    _make_build(builds, "a", min_api=4)
    _make_build(builds, "b", min_api=9)

    assert pick_build(builds, api_version=3) is None


def test_pick_ignores_broken_folder(tmp_path: Path) -> None:
    builds = tmp_path / "builds"
    good = _make_build(builds, "good", min_api=1, built_at="2026-12-01T10:00:00.000Z")

    # A stray file, a folder without build.json, and folders with bad manifests.
    (builds / "stray.txt").write_text("x", encoding="utf-8")
    (builds / "no_manifest").mkdir()
    bad_json = builds / "bad_json"
    bad_json.mkdir()
    (bad_json / "build.json").write_text("{not json", encoding="utf-8")
    missing_key = builds / "missing_key"
    missing_key.mkdir()
    (missing_key / "build.json").write_text(json.dumps({"hash": "h", "minApiVersion": 1}), encoding="utf-8")
    mistyped = builds / "mistyped"
    mistyped.mkdir()
    (mistyped / "build.json").write_text(
        json.dumps({"hash": "h", "minApiVersion": "1", "built_at": "2026-12-03T10:00:00.000Z"}),
        encoding="utf-8",
    )
    bad_date = builds / "bad_date"
    bad_date.mkdir()
    (bad_date / "build.json").write_text(
        json.dumps({"hash": "h", "minApiVersion": 1, "built_at": "yesterday"}),
        encoding="utf-8",
    )
    top_list = builds / "top_list"
    top_list.mkdir()
    (top_list / "build.json").write_text("[1, 2]", encoding="utf-8")

    assert pick_build(builds, api_version=3) == good


def test_pick_returns_none_when_builds_dir_missing(tmp_path: Path) -> None:
    assert pick_build(tmp_path / "does_not_exist", api_version=3) is None


def test_pick_tie_break_uses_larger_hash(tmp_path: Path) -> None:
    builds = tmp_path / "builds"
    same_time = "2026-12-03T10:00:00.000Z"
    _make_build(builds, "dir_a", hash_value="aaa", built_at=same_time)
    _make_build(builds, "dir_z", hash_value="zzz", built_at=same_time)

    assert pick_build(builds, api_version=1) == builds / "dir_z"


def test_pick_hash_with_dotdot_stays_inside_builds_dir(tmp_path: Path) -> None:
    builds = tmp_path / "builds"
    _make_build(builds, "traversal", hash_value="../x", built_at="2026-12-03T10:00:00.000Z")

    result = pick_build(builds, api_version=1)

    assert result is None or builds in result.parents


def test_pick_survives_oserror(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    builds = tmp_path / "builds"
    _make_build(builds, "good", built_at="2026-12-01T10:00:00.000Z")
    # The broken folder is newer, so it would win if it were read.
    _make_build(builds, "bad", built_at="2026-12-03T10:00:00.000Z")

    real_is_file = Path.is_file
    real_is_dir = Path.is_dir

    def _is_file(self: Path) -> bool:
        if self.parent.name == "bad":
            raise PermissionError("denied")
        return real_is_file(self)

    def _is_dir(self: Path) -> bool:
        if self.name == "bad":
            raise PermissionError("denied")
        return real_is_dir(self)

    monkeypatch.setattr(Path, "is_file", _is_file)
    monkeypatch.setattr(Path, "is_dir", _is_dir)

    assert pick_build(builds, api_version=1) == builds / "good"


def test_pick_compares_timestamps_not_strings(tmp_path: Path) -> None:
    builds = tmp_path / "builds"
    # Same instant written with different offsets: string order would be wrong.
    _make_build(builds, "offset", built_at="2026-12-03T12:00:00+02:00")  # 10:00 UTC
    _make_build(builds, "utc", built_at="2026-12-03T10:30:00.000Z")  # 10:30 UTC, later

    assert pick_build(builds, api_version=1) == builds / "utc"
