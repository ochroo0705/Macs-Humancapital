"""Rights and cache rules for the employee photo endpoint. Request-free: the API router maps the answers to HTTP.

Who may see a photo is the employee page's own rule (`access.visible_employees`), so a person outside the user's
data scope gets the same answer as a missing one.
"""

from collections.abc import Iterable

from accounts.models import User

from employees import access
from employees.models import Employee

# The square sizes the React pages ask for (the 1x and 2x/3x sizes of the list, rail and header thumbnails).
ALLOWED_SIDES = (72, 80, 144, 160, 216, 240)
CACHE_CONTROL = "private, max-age=86400"


def can_view_employee_photo(user: User, pk: int) -> Employee | None:
    """The employee with this pk when `user` may see them in the employee page's rules; None otherwise."""
    if not user.is_authenticated:
        return None
    return access.visible_employees(user).filter(pk=pk).first()


def visible_pks(user: User, pks: Iterable[int]) -> set[int]:
    """The pks among `pks` whose photo `user` may see, by the same rule as can_view_employee_photo, in one query."""
    if not user.is_authenticated:
        return set()
    return set(access.visible_employees(user).filter(pk__in=list(pks)).values_list("pk", flat=True))


def etag_matches(if_none_match: str, etag: str) -> bool:
    """True when an If-None-Match header names the ETag (a quoted digest; a weak W/ prefix or a list also count)."""
    if not if_none_match:
        return False
    if if_none_match.strip() == "*":
        return True
    candidates = [part.strip() for part in if_none_match.split(",")]
    return any(part.removeprefix("W/") == etag for part in candidates)
