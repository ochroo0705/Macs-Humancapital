import pytest

from retirement_inventory.report import (
    OVERRIDES,
    RouteClass,
    _route_dict,
    assert_complete,
    classify,
    render_markdown,
)
from retirement_inventory.routes import RouteRow


def _row(pattern: str, ported: bool = False, name: str | None = None) -> RouteRow:
    return RouteRow(
        pattern=pattern,
        name=name,
        view="x.views.y",
        module="x.views",
        app="x",
        ported=ported,
    )


def _by_pattern(classes):
    return {item.row.pattern: item for item in classes}


def test_ported_row_is_page_replaced():
    result = _by_pattern(classify([_row("employees/<int:pk>/", ported=True)], {}, {}))
    assert result["employees/<int:pk>/"].klass == "page-replaced"


def test_non_ported_row_with_path_caller_is_needs_api():
    rows = [_row("employees/<int:pk>/save/")]
    path_callers = {"employees/<int:pk>/save/": ["web/src/x.tsx:10"]}
    result = _by_pattern(classify(rows, path_callers, {}))
    item = result["employees/<int:pk>/save/"]
    assert item.klass == "needs-api"
    assert item.path_callers == ["web/src/x.tsx:10"]


def test_non_ported_row_with_reverse_caller_is_needs_api():
    rows = [_row("reports/<int:pk>/x/")]
    reverse_callers = {"reports/<int:pk>/x/": ["app/reports/views.py:3"]}
    result = _by_pattern(classify(rows, {}, reverse_callers))
    assert result["reports/<int:pk>/x/"].klass == "needs-api"


def test_non_ported_row_without_callers_is_dead():
    result = _by_pattern(classify([_row("zzz/never/")], {}, {}))
    assert result["zzz/never/"].klass == "dead"


def test_override_wins_even_without_callers():
    assert OVERRIDES["login/"][0] == "needs-api"
    result = _by_pattern(classify([_row("login/")], {}, {}))
    item = result["login/"]
    assert item.klass == "needs-api"
    assert item.note


def test_assert_complete_raises_when_admin_key_missing():
    inv = {
        "routes": [],
        "templates": [],
        "static": [],
        "banned_imports": [],
        "handoffs": [],
        "dynamic_includes": [],
        "translations": {},
    }
    try:
        assert_complete(inv)
    except AssertionError as exc:
        assert "admin" in str(exc)
    else:
        raise AssertionError("assert_complete should raise when 'admin' is missing")


def _tiny_inventory(admin_rows):
    return {
        "routes": [],
        "templates": [],
        "static": [],
        "admin": admin_rows,
        "admin_refs": [],
        "logentry_users": [],
        "banned_imports": [],
        "handoffs": [],
        "dynamic_includes": [],
        "translations": {"only_templates_or_admin": [], "unused": [], "total": 0},
    }


def test_render_markdown_has_rulings_section_and_one_line_per_uncovered_admin_row():
    admin_rows = [
        {"model": "employees.JobRecord", "admin_class": "JobAdmin", "covered_by": [], "overrides": []},
        {"model": "accounts.User", "admin_class": "UserAdmin", "covered_by": ["users"], "overrides": []},
        {"model": "employees.ActivityEntry", "admin_class": "ActivityAdmin", "covered_by": [], "overrides": []},
    ]
    text = render_markdown(_tiny_inventory(admin_rows))
    assert "Rulings needed from the user" in text
    rulings = text.split("Rulings needed from the user", 1)[1]
    ruling_lines = [line for line in rulings.splitlines() if line.startswith("- `")]
    assert len([line for line in ruling_lines if "`employees.JobRecord`" in line]) == 1
    assert len([line for line in ruling_lines if "`employees.ActivityEntry`" in line]) == 1
    assert not any("`accounts.User`" in line for line in ruling_lines)


def test_template_with_dynamic_ref_is_not_flagged_and_shows_dynamic_file():
    inv = _tiny_inventory([])
    inv["templates"] = [
        {
            "name": "employees/selfform/step.html",
            "kind": "page",
            "app": "employees",
            "file": "app/employees/templates/employees/selfform/step.html",
            "py_refs": [],
            "template_refs": [],
            "dynamic_refs": ["app/employees/forms.py"],
        }
    ]
    text = render_markdown(inv)
    row = [line for line in text.splitlines() if line.startswith("| employees/selfform/step.html")]
    assert len(row) == 1
    assert "dynamic: app/employees/forms.py" in row[0]
    assert "unreferenced" not in row[0]


def test_static_file_with_static_ref_is_not_flagged():
    inv = _tiny_inventory([])
    inv["static"] = [
        {
            "path": "vendor/golos/Golos.woff2",
            "kind": "woff2",
            "template_refs": [],
            "settings_refs": [],
            "web_refs": [],
            "static_refs": ["app/static/css/input.css"],
        }
    ]
    text = render_markdown(inv)
    row = [line for line in text.splitlines() if line.startswith("| vendor/golos/Golos.woff2")]
    assert len(row) == 1
    assert "app/static/css/input.css" in row[0]
    assert "unreferenced" not in row[0]


def test_named_in_is_split_into_old_ui_and_live():
    row = _row("employees/<int:pk>/x/", name="emp_x")
    named = [
        "app/employees/templates/employees/a.html:3",
        "app/employees/views.py:4",
        "app/static/js/legacy.js:2",
        "app/employees/services.py:9",
    ]
    route = _route_dict(RouteClass(row, "dead", [], [], ""), named)
    assert route["named_in_old_ui"] == named[:3]
    assert route["named_in_live"] == [named[3]]


def test_markdown_shows_split_and_counts_dead_routes_with_live_callers():
    def route(pattern, klass, old, live):
        return {
            "pattern": pattern,
            "name": None,
            "view": "x.views.y",
            "module": "x.views",
            "app": "x",
            "ported": False,
            "class": klass,
            "override": False,
            "path_callers": [],
            "reverse_callers": [],
            "named_in": [*old, *live],
            "named_in_old_ui": list(old),
            "named_in_live": list(live),
            "note": "",
        }

    inv = _tiny_inventory([])
    inv["routes"] = [
        route("a/", "dead", [], ["app/x/services.py:5"]),
        route("b/", "dead", ["app/x/templates/x/b.html:1"], []),
        route("c/", "needs-api", [], ["app/x/api.py:2"]),
    ]
    text = render_markdown(inv)
    assert "- Dead routes with live callers (examine first in P3): 1" in text
    assert "old UI 0" in text and "live 1" in text
    assert "old UI 1" in text


def test_assert_complete_names_public_welcome_when_welcome_app_is_missing(settings):
    settings.INSTALLED_APPS = [app for app in settings.INSTALLED_APPS if app != "welcome"]
    with pytest.raises(AssertionError, match="PUBLIC_WELCOME"):
        assert_complete(_tiny_inventory([]))
