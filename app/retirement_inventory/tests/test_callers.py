from retirement_inventory.callers import (
    _reverse_hits,
    _static_js_hits,
    find_handoffs,
    find_path_callers,
    find_reverse_callers,
    path_regex,
)
from retirement_inventory.routes import RouteRow


def _row(pattern: str, name: str | None = None) -> RouteRow:
    return RouteRow(
        pattern=pattern,
        name=name,
        view="x.views.y",
        module="x.views",
        app="x",
        ported=False,
    )


def test_path_regex_matches_template_literal_with_interpolation():
    assert path_regex("employees/<int:pk>/save/").search("`/employees/${pk}/save/`")


def test_path_regex_matches_plain_string_with_number():
    assert path_regex("employees/<int:pk>/save/").search('"/employees/12/save/"')


def test_path_regex_does_not_match_longer_path():
    assert not path_regex("employees/<int:pk>/save/").search('"/employees/12/save/extra/"')


def test_path_regex_does_not_match_api_prefixed_path():
    assert not path_regex("employees/<int:pk>/").search('"/api/v1/employees/12/"')


def test_path_regex_accepts_regex_style_route_without_raising():
    compiled = path_regex("^media/(?P<path>.*)$")
    assert compiled.search('"/media/a/b.png"')


def test_find_path_callers_finds_web_source_for_employee_detail():
    hits = find_path_callers(_row("employees/<int:pk>/"))
    assert hits, "expected at least one web/src caller"
    assert all(hit.startswith("web/src/") or hit.startswith("front_server/") for hit in hits)
    assert all(":" in hit for hit in hits)


def test_find_path_callers_returns_empty_for_unused_route():
    assert find_path_callers(_row("zzz/never/")) == []


def test_find_reverse_callers_returns_empty_for_unknown_name():
    assert find_reverse_callers(_row("zzz/never/", name="nonexistent_name")) == []


def test_find_reverse_callers_returns_empty_when_route_has_no_name():
    assert find_reverse_callers(_row("zzz/never/", name=None)) == []


def test_find_handoffs_includes_app_link():
    hits = find_handoffs()
    assert any(hit.startswith("web/src/lib/AppLink.tsx:") for hit in hits)


def test_path_regex_matches_without_trailing_slash():
    compiled = path_regex("employees/<int:pk>/save/")
    assert compiled.search("`/employees/${pk}/save`")
    assert compiled.search('"/employees/12/save"')


def test_path_regex_still_rejects_longer_path_without_slash_tail():
    assert not path_regex("employees/<int:pk>/save/").search('"/employees/12/saved"')


def test_reverse_lazy_is_a_reverse_caller():
    hits = _reverse_hits(
        _row("x/<int:pk>/", name="detail"),
        [("app/x/services/a.py", 'URL = reverse_lazy("detail")\n')],
    )
    assert hits == ["app/x/services/a.py:1"]


def test_namespaced_reverse_matches_part_after_colon():
    hits = _reverse_hits(
        _row("x/<int:pk>/", name="detail"),
        [("app/x/services/a.py", 'u = reverse("admin:detail", args=[1])\n')],
    )
    assert hits == ["app/x/services/a.py:1"]


def test_full_namespaced_name_matches_when_route_name_has_colon():
    hits = _reverse_hits(
        _row("x/", name="ns:name"),
        [("app/x/services/a.py", 'u = reverse("ns:name")\n')],
    )
    assert hits == ["app/x/services/a.py:1"]


def test_name_on_the_line_after_reverse_is_reported_with_its_own_line():
    text = "x = 1\nu = reverse(\n    \"detail\",\n    args=[1],\n)\n"
    hits = _reverse_hits(_row("x/<int:pk>/", name="detail"), [("app/x/services/a.py", text)])
    assert hits == ["app/x/services/a.py:3"]


def test_reverse_of_a_different_name_does_not_match():
    hits = _reverse_hits(
        _row("x/", name="detail"),
        [("app/x/services/a.py", 'u = reverse("detail2")\n')],
    )
    assert hits == []


def test_static_js_literal_path_is_a_labelled_caller():
    lines = [("app/static/js/legacy.js", 3, "fetch(`/employees/${id}/save/`)")]
    hits = _static_js_hits(_row("employees/<int:pk>/save/"), lines)
    assert hits == ["static-js:app/static/js/legacy.js:3"]
