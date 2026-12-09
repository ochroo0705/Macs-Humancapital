"""The employee page header stops repeating the key facts at lg and up (plan 2026-11-09-employee-page-one-scroll, T5).

At lg and up the facts card in the rail is the permanent home of the key facts, so the header's four-fact strip is
hidden there (lg:hidden) and shown only below lg, where the rail does not exist. The contract end and the employee
type stay visible in the Work section for lg users.
"""

from pathlib import Path

from accounts.models import User
from django.contrib.auth.models import Group
from django.test import Client

DETAIL_TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "employees" / "detail.html"
STRIP_LABELS = ("Ажилд орсон", "Ажилтны төрөл", "Гэрээ дуусах", "Шууд удирдлага")


def login_as(client: Client, role: str, name: str = "viewer") -> User:
    user = User.objects.create_user(name, password="x-long-pass-123")  # noqa: S106
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)
    return user


def _header_strip(body: str) -> tuple[str, str]:
    """The opening tag of the four-fact strip, and the strip's text (up to the tab card that follows the header)."""
    start = body.index('<div class="mt-4 grid grid-cols-2')
    end = body.index('<div class="mt-6 rounded-xl border border-slate-200 bg-surface">', start)
    return body[start : body.index(">", start) + 1], body[start:end]
