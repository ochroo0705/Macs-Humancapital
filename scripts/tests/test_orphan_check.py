"""Tests for scripts/orphan_check.py, run against a temporary repo tree."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orphan_check import find_orphans  # noqa: E402


def _write(root: Path, rel: str, text: str = "") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_tree(root: Path) -> None:
    # logs: the app under test. Its views reference page.html and PageForm, but views never count.
    _write(
        root,
        "app/logs/views.py",
        "from logs.forms import PageForm\n\n"
        "def page(request):\n"
        "    return render(request, 'logs/page.html', {'form': PageForm()})\n",
    )
    _write(
        root,
        "app/logs/forms.py",
        "class PageForm(forms.Form):\n    pass\n\n\nclass ApiForm(forms.Form):\n    pass\n",
    )
    _write(root, "app/logs/templatetags/__init__.py")
    _write(root, "app/logs/templatetags/x_tags.py", "register = object()\n")
    _write(
        root,
        "app/logs/templates/logs/page.html",
        "{% load x_tags %}\n"
        "<script src=\"{% static 'js/only.js' %}\"></script>\n"
        "{% include \"logs/_part.html\" %}\n",
    )
    _write(root, "app/logs/templates/logs/_part.html", "<p>part</p>\n")
    _write(root, "app/static/js/only.js", "console.log('only');\n")
    # other: an outside app whose Python and template keep some logs and other names alive.
    _write(
        root,
        "app/other/service.py",
        "from logs.forms import ApiForm\n\n"
        "def run(request):\n"
        "    return render(request, 'other/keep.html', {'form': ApiForm()})\n",
    )
    _write(root, "app/other/templates/other/keep.html", "<p>keep</p>\n")


def _values(found: list[tuple[str, str]], kind: str) -> set[str]:
    return {value for got_kind, value in found if got_kind == kind}


def test_reports_one_orphan_of_each_kind_and_not_the_referenced_ones(tmp_path: Path) -> None:
    _build_tree(tmp_path)

    found = find_orphans(tmp_path, "logs")

    templates = _values(found, "template")
    assert "app/logs/templates/logs/page.html" in templates
    assert "app/logs/templates/logs/_part.html" in templates  # transitive: only page.html includes it
    assert not any("keep.html" in value for value in templates)

    assert "app/static/js/only.js" in _values(found, "static")

    assert "app/logs/templatetags/x_tags.py" in _values(found, "templatetag")

    forms = _values(found, "form")
    assert "app/logs/forms.py:PageForm" in forms
    assert not any("ApiForm" in value for value in forms)


def test_other_app_has_no_orphans_for_its_referenced_template(tmp_path: Path) -> None:
    _build_tree(tmp_path)

    found = find_orphans(tmp_path, "other")

    assert not any("keep.html" in value for _, value in found)
