"""The table's address parameters as data (assistant.ws_query): no database, no request. The address is a Django
QueryDict, the same object the table views read."""

from django.http import QueryDict

from assistant.ws_query import TableQuery, effective_spec, page_of, spec_of
from assistant.ws_sql import Filter, Spec, spec_from_json, spec_to_json, usable_columns

USABLE = ("NAME", "DEPT", "HIRED", "N")
COLUMNS = ("NAME", "DEPT", "HIRED")


def test_from_get_collects_repeated_params() -> None:
    get = QueryDict(
        "sort=NAME:asc&sort=DEPT:desc&f=NAME|contains|a&f=DEPT|eq|X&cols=NAME,DEPT&cols=HIRED&page=2&group=DEPT"
    )
    query = TableQuery.from_get(get)
    assert query.sort == ("NAME:asc", "DEPT:desc")
    assert query.f == ("NAME|contains|a", "DEPT|eq|X")
    assert query.cols == ("NAME,DEPT", "HIRED")
    assert query.page == "2"
    assert query.group == "DEPT"


def test_explicit_only_for_the_five_table_params() -> None:
    assert TableQuery.from_get(QueryDict("view=chart&_=123")).explicit is False
    assert TableQuery.from_get(QueryDict("")).explicit is False
    for name in ("page", "sort", "f", "cols", "group"):
        assert TableQuery.from_get(QueryDict(f"{name}=")).explicit is True, name


def test_page_of_rejects_non_ascii_digits_and_overlarge() -> None:
    assert page_of("2") == 2
    assert page_of(" 3 ") == 3
    assert page_of(None) == 0
    assert page_of("١٢") == 0  # Arabic-Indic digits: int() of them is not used
    assert page_of("999999999") == 0
    assert page_of("1234567") == 0
    assert page_of("10000") == 10000
    assert page_of("10001") == 0


def test_spec_of_drops_unknown_column_op_direction_nul_and_count_group() -> None:
    get = QueryDict("sort=NOPE:up&sort=name:DESC&f=NOPE|eq|x&f=NAME|bogus|x&f=NAME|eq|a%00b&group=N&cols=NOPE,NAME")
    spec = spec_of(TableQuery.from_get(get), USABLE)
    assert spec.sort == (("NAME", "desc"),)
    assert spec.filters == ()
    assert spec.group_by == ""
    assert spec.columns == ("NAME",)


def test_spec_of_caps_five_sorts_ten_filters_and_pipe_in_value() -> None:
    usable = ("NAME", "A1", "A2", "A3", "A4", "A5", "A6")
    get = QueryDict("&".join([f"sort=A{i}:asc" for i in range(1, 7)] + [f"f=A1|contains|v{i}" for i in range(12)]))
    spec = spec_of(TableQuery.from_get(get), usable)
    assert len(spec.sort) == 5
    assert len(spec.filters) == 10
    assert spec.filters[-1] == Filter("A1", "contains", "v9")

    piped = spec_of(TableQuery.from_get(QueryDict("f=NAME|contains|a|b")), usable)
    assert piped.filters == (Filter("NAME", "contains", "a|b"),)


def test_spec_of_form_fields_add_one_filter() -> None:
    get = QueryDict("fcol=name&fop=eq&fval=Бат")
    assert spec_of(TableQuery.from_get(get), USABLE).filters == (Filter("NAME", "eq", "Бат"),)
    bad = QueryDict("fcol=name&fop=bogus&fval=Бат")
    assert spec_of(TableQuery.from_get(bad), USABLE).filters == ()


def test_effective_spec_restores_saved_when_not_explicit() -> None:
    saved = spec_to_json(Spec(columns=("NAME",), sort=(("NAME", "desc"),)))
    spec = effective_spec(TableQuery.from_get(QueryDict("view=table")), saved, COLUMNS, usable_columns(COLUMNS))
    assert spec.columns == ("NAME",)
    assert spec.sort == (("NAME", "desc"),)
    assert spec.filters == ()
    assert spec.group_by == ""


def test_effective_spec_round_trips_and_drops_columns_the_sql_lacks() -> None:
    usable = ("NAME", "DEPT")
    get = QueryDict("cols=NAME,HIRED&sort=NAME:asc&page=3")
    spec = effective_spec(TableQuery.from_get(get), "", ("NAME", "DEPT"), usable)
    assert spec.columns == ("NAME",)
    assert spec.sort == (("NAME", "asc"),)
    assert spec_from_json(spec_to_json(spec), ("NAME", "DEPT")) == spec
