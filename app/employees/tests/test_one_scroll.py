"""The employee page's three tabs are stacked sections in one scroll (plan 2026-11-09-employee-page-one-scroll, task 3).

Work, salary and personal are all visible, in that order, on one page; the rail and the narrow-screen bar are anchor
links that scroll to them. Permission rules stay: no salary section or link without can_view_salary, no personal
section or link without can_view_personal. The script behaviour is checked by its hooks in the page (there is no DOM
in the test run).
"""

import re

import pytest

pytestmark = pytest.mark.django_db

SECTION_TITLES = {"work": "Ажил", "salary": "Цалин, даатгал", "personal": "Хувийн"}


def _open_tag(body: str, name: str) -> str:
    match = re.search(rf'<section id="tab-{name}"[^>]*>', body)
    assert match is not None, f"section tab-{name} is missing"
    return match.group(0)
