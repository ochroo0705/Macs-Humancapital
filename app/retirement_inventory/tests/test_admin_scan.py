from retirement_inventory.admin_scan import collect_admin, find_admin_refs, find_logentry_users


def _row(model: str):
    rows = [row for row in collect_admin() if row.model == model]
    assert len(rows) == 1, f"expected one admin row for {model}, got {len(rows)}"
    return rows[0]


def test_collect_admin_has_at_least_19_rows():
    # The plan said ">= 19" (design measured 20 admin.register entries; one decorator registers two models).
    assert len(collect_admin()) >= 19


def test_user_row_is_covered_by_users_and_overrides_get_queryset():
    row = _row("accounts.User")
    assert "users" in row.covered_by
    assert any(item.startswith("get_queryset @ app/accounts/admin.py:") for item in row.overrides)


def test_activity_entry_row_has_no_screen():
    row = _row("employees.ActivityEntry")
    assert row.covered_by == ()


def test_activity_entry_row_lists_inherited_readonly_overrides():
    # ActivityAdmin inherits has_add/change/delete_permission from ReadOnlyAdmin in the same project file.
    row = _row("employees.ActivityEntry")
    assert any(item.startswith("has_add_permission @ app/employees/admin.py:") for item in row.overrides)


def test_admin_refs_include_slots_module():
    refs = find_admin_refs()
    assert any(line.startswith("app/api/slots.py:") for line in refs)


def test_admin_refs_skip_admin_modules():
    refs = find_admin_refs()
    assert not any(line.startswith("app/employees/admin.py:") for line in refs)


def test_logentry_users_include_checklists_module():
    users = find_logentry_users()
    assert any(line.startswith("app/adminpanel/checklists.py:") for line in users)
