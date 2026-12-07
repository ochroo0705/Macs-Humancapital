from pathlib import Path

from retirement_inventory.coupling import Violation, find_banned_imports, is_protected
from retirement_inventory.paths import APP


def _write(root: Path, rel_path: str, text: str) -> Path:
    p = root / rel_path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def _find(rows, file_suffix):
    return [r for r in rows if r.file.endswith(file_suffix)]


def test_from_views_import_in_protected_file_is_reported(tmp_path):
    _write(tmp_path, "api/a.py", "from employees.views import X\n")
    rows = find_banned_imports(tmp_path)
    assert len(rows) == 1
    assert rows[0].file.endswith("api/a.py")
    assert rows[0].line == 1
    assert rows[0].module == "employees.views"
    assert rows[0].names == ("X",)


def test_same_import_outside_protected_dirs_is_not_reported(tmp_path):
    _write(tmp_path, "employees/views.py", "from employees.views import X\n")
    assert find_banned_imports(tmp_path) == []


def test_function_level_import_is_found(tmp_path):
    _write(
        tmp_path,
        "api/b.py",
        "def handler():\n    from x import views_apply\n    return views_apply\n",
    )
    rows = find_banned_imports(tmp_path)
    assert len(rows) == 1
    assert rows[0].line == 2
    assert rows[0].names == ("views_apply",)


def test_django_contrib_admin_import_is_found(tmp_path):
    _write(tmp_path, "hr_mcp/c.py", "from django.contrib import admin\n")
    rows = find_banned_imports(tmp_path)
    assert len(rows) == 1
    assert rows[0].module == "django.contrib"
    assert rows[0].names == ("admin",)


def test_django_shortcuts_render_is_found_but_redirect_alone_is_not(tmp_path):
    _write(tmp_path, "api/d.py", "from django.shortcuts import render, redirect\n")
    _write(tmp_path, "api/e.py", "from django.shortcuts import redirect\n")
    rows = find_banned_imports(tmp_path)
    assert [r.file.split("/")[-1] for r in rows] == ["d.py"]
    assert rows[0].names == ("render", "redirect")


def test_django_template_import_is_found(tmp_path):
    _write(tmp_path, "services/f.py", "import django.template.loader\n")
    rows = find_banned_imports(tmp_path)
    assert len(rows) == 1
    assert rows[0].module == "django.template.loader"


def test_syntax_error_yields_one_row(tmp_path):
    _write(tmp_path, "api/broken.py", "def broken(:\n")
    rows = find_banned_imports(tmp_path)
    assert len(rows) == 1
    assert isinstance(rows[0], Violation)
    assert rows[0].module == "<syntax error>"


def test_test_files_and_migrations_are_skipped(tmp_path):
    _write(tmp_path, "api/test_x.py", "from employees.views import X\n")
    _write(tmp_path, "api/tests/y.py", "from employees.views import X\n")
    _write(tmp_path, "models.py", "from employees.views import X\n")
    _write(tmp_path, "employees/migrations/0001.py", "from employees.views import X\n")
    rows = find_banned_imports(tmp_path)
    assert len(rows) == 1
    assert rows[0].file.endswith("models.py")


def test_is_protected_rules(tmp_path):
    assert is_protected(tmp_path / "api" / "a.py", root=tmp_path)
    assert is_protected(tmp_path / "adminpanel" / "x.py", root=tmp_path)
    assert is_protected(tmp_path / "employees" / "services" / "s.py", root=tmp_path)
    assert is_protected(tmp_path / "employees" / "models.py", root=tmp_path)
    assert not is_protected(tmp_path / "employees" / "views.py", root=tmp_path)
    assert not is_protected(tmp_path / "api" / "test_a.py", root=tmp_path)


def test_real_tree_lists_api_employee_importing_employees_views():
    rows = find_banned_imports(APP)
    hits = [r for r in rows if r.file == "app/api/employee.py"]
    assert hits, "expected app/api/employee.py to import employees.views"
    assert any(r.module == "employees.views" for r in hits)
