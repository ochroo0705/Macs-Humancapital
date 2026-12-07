"""Tests for the layering scanner (rule v1) in app/tests_guard/layering.py."""

from pathlib import Path

from tests_guard.layering import Violation, find_violations, is_protected, key


def _write(root: Path, rel_path: str, text: str) -> Path:
    p = root / rel_path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def _find(rows, file_suffix):
    return [r for r in rows if r.file.endswith(file_suffix)]


def test_from_views_import_in_protected_file_is_reported(tmp_path):
    _write(tmp_path, "api/a.py", "from employees.views import X\n")
    rows = find_violations(tmp_path)
    assert len(rows) == 1
    assert rows[0].file.endswith("api/a.py")
    assert rows[0].line == 1
    assert rows[0].module == "employees.views"
    assert rows[0].names == ("X",)


def test_same_import_outside_protected_dirs_is_not_reported(tmp_path):
    _write(tmp_path, "employees/views.py", "from employees.views import X\n")
    assert find_violations(tmp_path) == []


def test_django_contrib_admin_import_in_adminpanel_is_reported(tmp_path):
    _write(tmp_path, "adminpanel/b.py", "from django.contrib import admin\n")
    rows = find_violations(tmp_path)
    assert len(rows) == 1
    assert rows[0].module == "django.contrib"
    assert rows[0].names == ("admin",)


def test_app_forms_module_is_allowed(tmp_path):
    _write(tmp_path, "api/f.py", "from employees.forms import F\n")
    assert find_violations(tmp_path) == []


def test_django_forms_is_allowed(tmp_path):
    _write(tmp_path, "api/g.py", "from django import forms\n")
    assert find_violations(tmp_path) == []


def test_hr_sql_views_is_not_a_view_module(tmp_path):
    _write(tmp_path, "hr_sql/h.py", "from hr_sql.views import v\n")
    assert find_violations(tmp_path) == []


def test_names_imported_from_a_package_are_checked(tmp_path):
    _write(tmp_path, "api/c.py", "from assistant import ws_views\n")
    rows = find_violations(tmp_path)
    assert len(rows) == 1
    assert rows[0].module == "assistant"
    assert rows[0].names == ("ws_views",)


def test_function_level_views_import_is_reported(tmp_path):
    _write(
        tmp_path,
        "api/b.py",
        "def handler():\n    from x.views_apply import K\n    return K\n",
    )
    rows = find_violations(tmp_path)
    assert len(rows) == 1
    assert rows[0].line == 2
    assert rows[0].module == "x.views_apply"


def test_django_template_import_is_reported(tmp_path):
    _write(
        tmp_path,
        "services/s.py",
        "from django.template.defaultfilters import floatformat\n",
    )
    rows = find_violations(tmp_path)
    assert len(rows) == 1
    assert rows[0].module == "django.template.defaultfilters"


def test_unfold_admin_in_models_is_reported(tmp_path):
    _write(tmp_path, "hr_mcp/models.py", "from unfold.admin import ModelAdmin\n")
    rows = find_violations(tmp_path)
    assert len(rows) == 1
    assert rows[0].module == "unfold.admin"


def test_admin_py_file_is_not_scanned(tmp_path):
    _write(tmp_path, "hr_mcp/admin.py", "from unfold.admin import ModelAdmin\n")
    _write(tmp_path, "hr_mcp/admin_extra.py", "")
    assert find_violations(tmp_path) == []


def test_syntax_error_yields_one_row(tmp_path):
    _write(tmp_path, "api/broken.py", "def broken(:\n")
    rows = find_violations(tmp_path)
    assert len(rows) == 1
    assert isinstance(rows[0], Violation)
    assert rows[0].module == "<syntax error>"


def test_key_is_file_and_module(tmp_path):
    v = Violation(file="app/api/a.py", line=3, module="employees.views", names=("X",))
    assert key(v) == "app/api/a.py | employees.views"


def test_test_files_migrations_and_management_are_skipped(tmp_path):
    _write(tmp_path, "api/test_x.py", "from employees.views import X\n")
    _write(tmp_path, "api/tests/y.py", "from employees.views import X\n")
    _write(tmp_path, "employees/migrations/0001.py", "from employees.views import X\n")
    _write(tmp_path, "api/management/commands/c.py", "from employees.views import X\n")
    _write(tmp_path, "models.py", "from employees.views import X\n")
    rows = find_violations(tmp_path)
    assert len(rows) == 1
    assert rows[0].file.endswith("models.py")


def test_retirement_inventory_is_not_scanned(tmp_path):
    _write(tmp_path, "retirement_inventory/r.py", "from employees.views import X\n")
    assert find_violations(tmp_path) == []


def test_is_protected_rules(tmp_path):
    assert is_protected(tmp_path / "api" / "a.py", root=tmp_path)
    assert is_protected(tmp_path / "adminpanel" / "x.py", root=tmp_path)
    assert is_protected(tmp_path / "employees" / "services" / "s.py", root=tmp_path)
    assert is_protected(tmp_path / "employees" / "models.py", root=tmp_path)
    assert not is_protected(tmp_path / "employees" / "views.py", root=tmp_path)
    assert not is_protected(tmp_path / "api" / "test_a.py", root=tmp_path)


def test_a_services_module_named_views_is_not_a_view_module(tmp_path):
    text = """from reports.services import exports, saved_views
from reports.services.saved_views import X
"""
    _write(tmp_path, "api/a.py", text)
    assert find_violations(tmp_path) == []


def test_from_django_import_template_is_reported(tmp_path):
    _write(tmp_path, "api/t.py", "from django import template\n")
    assert len(find_violations(tmp_path)) == 1
