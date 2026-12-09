from __future__ import annotations

import pytest

from gateway.pages import not_found_page, offline_page, update_pending_page

PAGES = [
    (not_found_page, "Хаяг олдсонгүй"),
    (offline_page, "Компанийн сервер холбогдсонгүй"),
    (update_pending_page, "Шинэчлэлт хүлээгдэж байна"),
]


@pytest.mark.parametrize("page_fn, heading", PAGES)
def test_pages_have_no_external_urls(page_fn, heading: str) -> None:
    html = page_fn().decode("utf-8")

    assert "http" not in html.lower()
    assert "<link" not in html.lower()
    assert "<script" not in html.lower()


@pytest.mark.parametrize("page_fn, heading", PAGES)
def test_page_has_heading_viewport_and_language(page_fn, heading: str) -> None:
    raw = page_fn()
    html = raw.decode("utf-8")

    assert isinstance(raw, bytes)
    assert '<html lang="mn">' in html
    assert '<meta charset="utf-8">' in html.lower()
    assert '<meta name="viewport"' in html
    assert heading in html


@pytest.mark.parametrize("page_fn, heading", PAGES)
def test_page_does_not_name_the_desktop_program(page_fn, heading: str) -> None:
    assert "XE4" not in page_fn().decode("utf-8")
