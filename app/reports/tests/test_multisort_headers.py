"""Header links for several sort keys: a plain click sorts by one column, Shift+click adds or flips a column."""

import html
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from accounts.models import User

from reports import staff_list
from reports.filters import Filters
from reports.page_rules import next_sort as _next_sort
from reports.table import build_table

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("current", "key", "append", "expected"),
    [
        ("", "name", False, "name"),  # a new column sorts ascending
        ("name", "name", False, "-name"),  # the same column again: descending
        ("-name", "name", False, "name"),  # and ascending again on the third click
        ("name,-age", "name", False, "name"),  # a plain click on one of several keys replaces them all
        ("name,-age", "dept", False, "dept"),  # a plain click on a third column replaces both keys
        ("", "name", True, "name"),  # Shift+click on an empty sort adds the column
        ("name", "age", True, "name,age"),  # a new column is added ascending, at the end
        ("name,-age", "dept", True, "name,-age,dept"),
        ("name,-age", "age", True, "name,age"),  # an existing column flips in place and keeps its place
        ("name,-age", "name", True, "-name,-age"),
        ("-name", "name", True, "name"),
        ("a,b,c,d,e", "f", True, "a,b,c,d,e"),  # at the five-key cap a new column changes nothing
        ("a,b,c,d,e", "a", True, "-a,b,c,d,e"),  # but an existing one still flips at the cap
    ],
)
def test_next_sort(current: str, key: str, append: bool, expected: str) -> None:
    assert _next_sort(current, key, append=append) == expected


def _header_addresses(page: str, attribute: str) -> list[str]:
    """The decoded addresses named by the header links' `attribute` (href or data-append)."""
    return [html.unescape(value) for value in re.findall(rf'{attribute}="([^"]*)"', page)]


def _sort_of(address: str) -> list[str]:
    return parse_qs(urlsplit(address).query).get("sort", [""])


def _has_visible_plain_arrow(page: str) -> bool:
    """True when a header carries a visible up arrow: the arrow span is not hidden with visibility."""
    found = re.findall(r'<span aria-hidden="true" style="([^"]*)">([^<]*)</span>', page)
    return any(text == "↑" and "visibility:hidden" not in style for style, text in found)


def test_sanitised_sort_is_the_table_sort(hr_user: User) -> None:
    table = build_table(staff_list.REPORT, hr_user, Filters(columns=("name", "bank"), sort="bank,name"))
    assert table.filters.sort == "name"


