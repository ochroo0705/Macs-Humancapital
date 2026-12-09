"""Plain formatting helpers for the employee and report pages (moved out of the retired template-tag library)."""

from collections.abc import Mapping
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from django.utils import timezone

from employees.models import Employee, EmployeeExt
from employees.money import group


def own_record(context: Mapping[str, Any]) -> bool | None:
    """True when the logged-in user has an employee record of their own («Миний хуудас» in the nav); None when the
    page has no request in its context.

    Asked once per request (the base template asks several times), so it costs one query per page.
    """
    request = context.get("request")
    if request is None:
        return None
    cached: bool | None = getattr(request, "_own_record", None)
    if cached is None:
        cached = bool(request.user.is_authenticated and EmployeeExt.objects.filter(user_id=request.user.pk).exists())
        request._own_record = cached
    return cached


def thumb(employee: Employee, side: int) -> str:
    """URL of the employee's photo cropped to a side x side px square ("" when no photo)."""
    from employees.images import thumbnail_url

    return thumbnail_url(employee, int(side))


def mnt(value: Decimal | str | None) -> str:
    """2500000 -> '2,500,000₮' (comma thousands, no decimals unless needed)."""
    if value is None or value == "":  # missing template variable renders as ""
        return "—"
    return f"{group(value)}₮"


def day_label(value: datetime, today: date) -> str:
    """Activity day heading: Өнөөдөр / Өчигдөр / 2026-10-12."""
    day = timezone.localtime(value).date()
    if day == today:
        return "Өнөөдөр"
    if day == today - timedelta(days=1):
        return "Өчигдөр"
    return day.isoformat()
