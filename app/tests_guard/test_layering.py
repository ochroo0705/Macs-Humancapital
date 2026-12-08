"""Layering guard (rule v1) on the real app tree, with the shrinking allow-list."""

from pathlib import Path

from tests_guard.layering import APP, BANNED_PREFIXES, find_violations, key, load_allowlist

ALLOWLIST = Path(__file__).resolve().parent / "layering_allowlist.txt"


def _raw_lines() -> list[str]:
    out = []
    for raw in ALLOWLIST.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out


def test_no_new_banned_imports():
    allowed = set(load_allowlist(ALLOWLIST))
    new = sorted({key(v) for v in find_violations(APP)} - allowed)
    assert not new, "new banned imports (fix them, do not add them to the allow-list):\n" + "\n".join(new)


def test_allowlist_has_no_stale_lines():
    current = {key(v) for v in find_violations(APP)}
    stale = [k for k in load_allowlist(ALLOWLIST) if k not in current]
    assert not stale, "allow-list lines whose violation is gone (remove them):\n" + "\n".join(stale)


def test_protected_packages_do_not_import_django_template():
    """P6: the protected packages (api, services, models, ...) never import the Django template engine.

    `django.template` is in BANNED_PREFIXES, so this also covers `from django import template`. Zero violations
    are expected and the allow-list has no template lines.
    """
    assert "django.template" in BANNED_PREFIXES
    found = [
        v
        for v in find_violations(APP)
        if v.module == "django.template"
        or v.module.startswith("django.template.")
        or (v.module == "django" and "template" in v.names)
    ]
    assert not found, "protected code imports django.template (use a plain module):\n" + "\n".join(
        f"{v.file}:{v.line}: {v.module}" for v in found
    )
    assert not [line for line in _raw_lines() if "django.template" in line]


def test_allowlist_is_sorted_and_unique():
    lines = _raw_lines()
    assert lines == sorted(lines)
    assert len(lines) == len(set(lines))
