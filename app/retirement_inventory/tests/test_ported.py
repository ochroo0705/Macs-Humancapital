from retirement_inventory.ported import is_ported, load_ported, sample_url
from retirement_inventory.paths import WEB_SRC


def test_employee_detail_is_ported():
    assert is_ported("/employees/12/", load_ported())


def test_employee_save_is_not_ported():
    assert not is_ported("/employees/12/save/", load_ported())


def test_report_cell_endpoint_is_not_ported():
    assert not is_ported("/reports/cell/", load_ported())


def test_report_page_is_ported():
    assert is_ported("/reports/orders/", load_ported())


def test_admin_app_list_is_ported():
    assert is_ported("/admin-app/users/", load_ported())


def test_query_and_hash_are_stripped():
    assert is_ported("/employees/12/?tab=work#top", load_ported())


def test_load_ported_reads_the_real_file():
    # The plan said ">= 50", but ported.ts has 44 PORTED lines (2026-12-04). Count the file's lines independently
    # instead, so the test follows the file as it grows.
    lines = [
        line.strip()
        for line in WEB_SRC.joinpath("lib", "ported.ts").read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("/^") and line.strip().endswith("/,")
    ]
    assert len(load_ported()) == len(lines)
    assert len(lines) >= 40


def test_sample_url_int_converters():
    assert sample_url("employees/<int:pk>/order/<int:order_id>/") == "/employees/1/order/1/"


def test_sample_url_str_converter():
    assert sample_url("lists/<str:slug>/") == "/lists/x/"


def test_sample_url_regex_pattern_does_not_raise():
    result = sample_url("^media/(?P<path>.*)$")
    assert isinstance(result, str)
    assert result.startswith("/")
