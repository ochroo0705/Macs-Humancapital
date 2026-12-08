"""Personal tab topic groups are collapsible <details> groups in one scroll (UI_RULES §8, plan 2026-11-09 task 4).

Each of the five groups is a <details data-pgroup="<key">; its <summary> shows the group title and one count chip per
section that has rows. The section menu in the page rail is gone.
"""

import re

import pytest
from django.template.loader import render_to_string

from .test_personal_views import lists, values_for  # noqa: F401  (lists: the fixture)

__all__ = ["lists"]  # the fixture, imported for the family test below

pytestmark = pytest.mark.django_db

GROUP_KEYS = ["basic", "edu", "award", "health", "other"]
GROUP_TITLES = {
    "basic": "Үндсэн мэдээлэл",
    "edu": "Боловсрол, туршлага",
    "award": "Шагнал, сахилга",
    "health": "Эрүүл мэнд, цэрэг",
    "other": "Бусад",
}


def _details_tags(body: str) -> list[str]:
    return re.findall(r"<details [^>]*data-pgroup=\"\w+\"[^>]*>", body)


def _tag_for(body: str, key: str) -> str:
    [tag] = [t for t in _details_tags(body) if f'data-pgroup="{key}"' in t]
    return tag


def _is_open(tag: str) -> bool:
    return re.search(r"\sopen(\s|>)", tag) is not None


def test_other_chip_refresh_hides_zero_of_n_fields() -> None:
    """The out-of-band refresh (_page_refresh.html) hides the «Бусад мэдээлэл» chip for a «0/5» count, like the chip."""
    empty = render_to_string("employees/_page_refresh.html", {"menu_sec": "other", "menu_count": "0/5"})
    filled = render_to_string("employees/_page_refresh.html", {"menu_sec": "other", "menu_count": "3/5"})
    assert 'id="menu-count-other" hx-swap-oob="true" class="invisible">0/5</span>' in empty
    assert 'class="invisible"' not in filled and ">3/5</span>" in filled
