"""Mongolian labels for the audit log's action and category codes (moved out of the retired template-tag library)."""

from accounts.audit import ACTIONS, Category


def action_label(code: str) -> str:
    """The Mongolian label of an action code; an unknown code shows as it is stored."""
    return ACTIONS.get(code, code)


def category_label(code: str) -> str:
    """The Mongolian label of a category code. The stored field has no choices, so `get_category_display` is blank."""
    return dict(Category.choices).get(code, code)
