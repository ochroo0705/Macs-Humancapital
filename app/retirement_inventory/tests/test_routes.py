from retirement_inventory.routes import collect_routes


def _by_pattern(rows):
    return {row.pattern: row for row in rows}


def test_collects_more_than_150_routes():
    assert len(collect_routes()) > 150


def test_admin_and_api_routes_are_excluded():
    for row in collect_routes():
        assert not row.pattern.startswith("admin/"), row.pattern
        assert not row.pattern.startswith("api/"), row.pattern


def test_class_based_view_shows_its_class_name():
    rows = _by_pattern(collect_routes())
    assert rows["login/"].view == "accounts.views.ThrottledLoginView"


def test_save_route_exists_and_is_not_ported():
    rows = _by_pattern(collect_routes())
    row = rows["employees/<int:pk>/save/"]
    assert row.ported is False


def test_employee_detail_route_is_ported():
    rows = _by_pattern(collect_routes())
    assert rows["employees/<int:pk>/"].ported is True


def test_apply_routes_are_loaded():
    assert any(row.pattern.startswith("apply/") for row in collect_routes())


def test_app_is_first_dotted_part_of_module():
    rows = _by_pattern(collect_routes())
    assert rows["login/"].app == "accounts"
