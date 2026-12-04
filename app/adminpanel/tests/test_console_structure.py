"""The admin console's structure: the tile groups come in a task order, and every permission has a help line."""

from pathlib import Path

import pytest
from accounts.admin_rules import PERMISSION_HELP, permission_help, permission_queryset
from accounts.models import User

from adminpanel.home import home_page
from adminpanel.registry import GROUP_ORDER, group_rank
from adminpanel.roles import permission_cards


def test_listed_groups_come_first_in_the_listed_order_then_the_rest_by_letter() -> None:
    labels = ["Хүсэлт", "Бүтэц", "Тохиргоо", "Аль нэг апп", "Хэрэглэгч ба эрх"]
    assert sorted(labels, key=group_rank) == ["Хэрэглэгч ба эрх", "Тохиргоо", "Бүтэц", "Аль нэг апп", "Хүсэлт"]


def test_home_groups_follow_the_order(db: None) -> None:
    admin = User.objects.create_superuser("console_order", password="x-long-pass-123")  # noqa: S106
    labels = [group["label"] for group in home_page(admin)["groups"]]
    listed = [label for label in labels if label in GROUP_ORDER]
    assert listed == [label for label in GROUP_ORDER if label in labels]
    assert labels[: len(listed)] == listed  # no unlisted group slips in front of a listed one
    assert "MACS өгөгдөл" not in labels and "Ажилтан" not in labels  # app names are regrouped by what they hold
    assert "Тохиргоо" in labels and "Туслах ба MCP" in labels  # the settings are together, the assistant too


def test_every_permission_in_the_role_form_has_a_help_line(db: None) -> None:
    missing = [
        f"{p.content_type.app_label}.{p.codename}" for p in permission_queryset() if not permission_help(p)
    ]
    assert missing == []


def test_help_lines_have_no_stale_keys(db: None) -> None:
    known = {f"{p.content_type.app_label}.{p.codename}" for p in permission_queryset()}
    assert set(PERMISSION_HELP) <= known


def test_role_editor_cards_carry_the_help(db: None) -> None:
    items = [item for card in permission_cards() for item in card["items"]]
    assert items and all(item["help"] for item in items)


@pytest.mark.parametrize("selector", ["#id_user_permissions", "#id_permissions"])
def test_card_layout_css_covers_the_user_form_and_the_role_form(selector: str) -> None:
    css = (Path(__file__).resolve().parents[2] / "static" / "css" / "admin_polish.css").read_text(encoding="utf-8")
    assert selector in css
