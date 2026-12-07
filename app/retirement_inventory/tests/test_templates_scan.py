from pathlib import Path

from retirement_inventory.paths import rel
from retirement_inventory.templates_scan import (
    collect_templates,
    find_dynamic_includes,
    find_render_calls,
)


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def make_tree(root: Path) -> None:
    write(root / "a" / "templates" / "a" / "x.html", "<p>x</p>")
    write(root / "a" / "templates" / "a" / "_row.html", "<tr></tr>")
    write(root / "a" / "templates" / "a" / "page.html", '{% include "a/_row.html" %}')
    write(root / "a" / "templates" / "a" / "dyn.html", "<div>\n{% include tpl_var %}\n</div>")
    write(root / "a" / "templates" / "404.html", "<h1>missing</h1>")
    write(root / "a" / "templates" / "admin" / "a" / "thing.html", "<p>admin</p>")
    write(
        root / "a" / "views.py",
        'from django.shortcuts import render\n\n\ndef v(request):\n'
        '    render_to_string("x")\n    return render(request, "a/x.html")\n',
    )
    write(
        root / "a" / "service.py",
        'def s():\n    return render_to_string("x")\n',
    )


def rows_by_name(root: Path) -> dict:
    return {row.name: row for row in collect_templates(root)}


def test_page_gets_app_kind_and_python_reference(tmp_path):
    make_tree(tmp_path)
    row = rows_by_name(tmp_path)["a/x.html"]
    assert row.app == "a"
    assert row.kind == "page"
    assert row.py_refs == (rel(tmp_path / "a" / "views.py"),)
    assert row.file == rel(tmp_path / "a" / "templates" / "a" / "x.html")


def test_partial_is_detected_and_its_including_template_is_listed(tmp_path):
    make_tree(tmp_path)
    row = rows_by_name(tmp_path)["a/_row.html"]
    assert row.kind == "partial"
    assert row.template_refs == ("a/page.html",)


def test_error_and_admin_kinds(tmp_path):
    make_tree(tmp_path)
    rows = rows_by_name(tmp_path)
    assert rows["404.html"].kind == "error"
    assert rows["admin/a/thing.html"].kind == "admin"


def test_dynamic_include_is_listed_with_its_line(tmp_path):
    make_tree(tmp_path)
    assert (rel(tmp_path / "a" / "templates" / "a" / "dyn.html"), 2) in find_dynamic_includes(tmp_path)


def test_quoted_include_is_not_dynamic(tmp_path):
    make_tree(tmp_path)
    files = [file for file, _line in find_dynamic_includes(tmp_path)]
    assert rel(tmp_path / "a" / "templates" / "a" / "page.html") not in files


def test_render_call_in_service_is_found_and_in_views_is_not(tmp_path):
    make_tree(tmp_path)
    calls = find_render_calls(tmp_path)
    files = [call.file for call in calls]
    assert rel(tmp_path / "a" / "service.py") in files
    assert rel(tmp_path / "a" / "views.py") not in files
    service = [call for call in calls if call.file == rel(tmp_path / "a" / "service.py")]
    assert service[0].line == 2
    assert service[0].call == "render_to_string("


def test_real_tree_has_at_least_228_templates():
    rows = collect_templates()
    assert len(rows) >= 228
    assert all(row.name and row.app and row.kind for row in rows)


def test_fstring_prefix_marks_matching_templates_dynamic(tmp_path):
    write(tmp_path / "reports" / "templates" / "reports" / "layouts" / "a4.html", "<p>a4</p>")
    write(tmp_path / "reports" / "templates" / "reports" / "other.html", "<p>other</p>")
    write(
        tmp_path / "reports" / "exporter.py",
        'def f(spec):\n    return f"reports/layouts/{spec.layout}.html"\n',
    )
    rows = rows_by_name(tmp_path)
    assert rows["reports/layouts/a4.html"].dynamic_refs == (rel(tmp_path / "reports" / "exporter.py"),)
    assert rows["reports/other.html"].dynamic_refs == ()


def test_concatenation_prefix_marks_matching_templates_dynamic(tmp_path):
    write(tmp_path / "emp" / "templates" / "employees" / "selfform" / "step.html", "<p>step</p>")
    write(
        tmp_path / "emp" / "forms.py",
        'def t(name):\n    return get_template("employees/selfform/" + name)\n',
    )
    row = rows_by_name(tmp_path)["employees/selfform/step.html"]
    assert row.dynamic_refs == (rel(tmp_path / "emp" / "forms.py"),)


def test_dynamic_prefix_in_test_file_does_not_count(tmp_path):
    write(tmp_path / "a" / "templates" / "a" / "x.html", "<p>x</p>")
    write(
        tmp_path / "a" / "tests" / "test_names.py",
        'name = f"a/{x}.html"\n',
    )
    assert rows_by_name(tmp_path)["a/x.html"].dynamic_refs == ()


def test_registration_templates_are_django_default(tmp_path):
    write(tmp_path / "accounts" / "templates" / "registration" / "login.html", "<form></form>")
    row = rows_by_name(tmp_path)["registration/login.html"]
    assert row.dynamic_refs == ("django-default",)


def test_plain_template_has_no_dynamic_refs(tmp_path):
    make_tree(tmp_path)
    assert rows_by_name(tmp_path)["a/x.html"].dynamic_refs == ()
