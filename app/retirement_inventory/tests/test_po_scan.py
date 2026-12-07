"""Tests for the translation scanner: msgids that only templates or admin.py use."""

from __future__ import annotations

from pathlib import Path

from retirement_inventory.paths import APP, rel
from retirement_inventory.po_scan import (
    msgid_uses,
    template_only_msgids,
    template_or_admin_only,
    unused_msgids,
)

PO_TEXT = """\
msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"

#: app/x/templates/x.html:3
msgid "Only in template"
msgstr "A"

#: app/x/templates/x.html:3
#: app/x/services.py:10
msgid "Template and service"
msgstr "B"

#: app/x/templates/x.html:7
msgid "Joined "
"multi line"
msgstr "C"

msgid "No references"
msgstr "D"

#: app/x/admin.py:4
msgid "Only in admin"
msgstr "E"
"""


def _write_po(tmp_path: Path, text: str) -> Path:
    po = tmp_path / "django.po"
    po.write_text(text, encoding="utf-8")
    return po


def test_entry_referenced_only_by_template_qualifies(tmp_path: Path) -> None:
    result = template_only_msgids(_write_po(tmp_path, PO_TEXT))
    assert "Only in template" in result


def test_entry_also_referenced_by_service_does_not_qualify(tmp_path: Path) -> None:
    result = template_only_msgids(_write_po(tmp_path, PO_TEXT))
    assert "Template and service" not in result


def test_multiline_msgid_is_joined_and_qualifies(tmp_path: Path) -> None:
    result = template_only_msgids(_write_po(tmp_path, PO_TEXT))
    assert "Joined multi line" in result


def test_entry_without_references_does_not_qualify(tmp_path: Path) -> None:
    result = template_only_msgids(_write_po(tmp_path, PO_TEXT))
    assert "No references" not in result


def test_admin_py_reference_qualifies(tmp_path: Path) -> None:
    result = template_only_msgids(_write_po(tmp_path, PO_TEXT))
    assert "Only in admin" in result


def test_real_tree_returns_a_list_without_raising() -> None:
    result = template_only_msgids()
    assert isinstance(result, list)
    assert all(isinstance(m, str) for m in result)


# --- reference-free scan: msgid_uses / template_or_admin_only / unused_msgids ---

USES_PO_TEXT = """\
msgid ""
msgstr ""

msgid "Only in template"
msgstr "A"

msgid "Template and service"
msgstr "B"

msgid "Only in admin"
msgstr "C"

msgid "Only in tests"
msgstr "D"

msgid "Only in migration"
msgstr "E"

msgid "Only in notes text"
msgstr "F"

msgid "Nowhere at all"
msgstr "G"

msgid ""
msgstr ""
"""


def _uses_tree(tmp_path: Path) -> tuple[Path, Path]:
    """Build a fake app tree and a .po file; return (po, root)."""
    po = tmp_path / "django.po"
    po.write_text(USES_PO_TEXT, encoding="utf-8")
    root = tmp_path / "app"
    files = {
        "x/templates/x.html": '{% trans "Only in template" %} {% trans "Template and service" %}',
        "x/services.py": 'msg = _("Template and service")',
        "x/admin.py": 'label = _("Only in admin")',
        "x/tests/test_x.py": 'assert "Only in tests"',
        "x/migrations/0001_init.py": 'verbose = "Only in migration"',
        "x/notes.txt": "Only in notes text",
        "locale/mn/LC_MESSAGES/django.po": 'msgid "Only in migration"',
    }
    for rel_path, body in files.items():
        f = root / rel_path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body, encoding="utf-8")
    return po, root


def test_msgid_uses_lists_repo_relative_files(tmp_path: Path) -> None:
    po, root = _uses_tree(tmp_path)
    uses = msgid_uses(po, root)
    assert uses["Only in template"] == [rel(root / "x" / "templates" / "x.html")]


def test_msgid_used_by_template_and_service_lists_both(tmp_path: Path) -> None:
    po, root = _uses_tree(tmp_path)
    uses = msgid_uses(po, root)
    assert uses["Template and service"] == [
        rel(root / "x" / "services.py"),
        rel(root / "x" / "templates" / "x.html"),
    ]


def test_template_only_msgid_qualifies_for_template_or_admin(tmp_path: Path) -> None:
    po, root = _uses_tree(tmp_path)
    result = template_or_admin_only(msgid_uses(po, root))
    assert "Only in template" in result


def test_msgid_also_used_by_service_does_not_qualify(tmp_path: Path) -> None:
    po, root = _uses_tree(tmp_path)
    result = template_or_admin_only(msgid_uses(po, root))
    assert "Template and service" not in result


def test_admin_py_only_msgid_qualifies(tmp_path: Path) -> None:
    po, root = _uses_tree(tmp_path)
    result = template_or_admin_only(msgid_uses(po, root))
    assert "Only in admin" in result


def test_tests_migrations_locale_and_other_suffixes_are_skipped(tmp_path: Path) -> None:
    po, root = _uses_tree(tmp_path)
    uses = msgid_uses(po, root)
    assert uses["Only in tests"] == []
    assert uses["Only in migration"] == []
    assert uses["Only in notes text"] == []


def test_msgid_used_nowhere_is_reported_unused(tmp_path: Path) -> None:
    po, root = _uses_tree(tmp_path)
    uses = msgid_uses(po, root)
    assert uses["Nowhere at all"] == []
    assert "Nowhere at all" in unused_msgids(uses)
    assert "Nowhere at all" not in template_or_admin_only(uses)


def test_unused_msgids_excludes_used_ones(tmp_path: Path) -> None:
    po, root = _uses_tree(tmp_path)
    unused = unused_msgids(msgid_uses(po, root))
    assert "Only in template" not in unused
    assert "Only in tests" in unused


def test_empty_msgid_header_is_not_a_key(tmp_path: Path) -> None:
    po, root = _uses_tree(tmp_path)
    assert "" not in msgid_uses(po, root)


def test_real_tree_uses_scan_without_raising() -> None:
    uses = msgid_uses()
    assert isinstance(uses, dict)
    assert len(uses) > 0
    assert all(isinstance(paths, list) for paths in uses.values())
    assert isinstance(template_or_admin_only(uses), list)
    assert isinstance(unused_msgids(uses), list)
