"""The «Хүсэлт» (requests) nav link: whether it shows, and the count of requests waiting for the user.

Plain function, not a template tag: the React nav (`api/nav.py`) and the accounts nav tag both call it with a context
mapping that holds the `request`. Moved here from the retired leave template-tag library (P5 stage 11b)."""

from typing import Any

from django.utils import timezone

from leave import access
from leave.services.approvers import may_decide, requests_active, waiting_for_cached


def requests_nav(context: Any) -> dict[str, Any]:
    """The «Хүсэлт» nav link: shown when approval is on and the user has requests to decide or may see them.

    The queue is worked out only for a user who could decide something, and once per request (kept on the request),
    so the base template can ask several times.
    """
    request = context["request"]
    cached: dict[str, Any] | None = getattr(request, "_leave_requests_nav", None)
    if cached is not None:
        return cached
    nav: dict[str, Any] = {"show": False, "count": 0}
    user = request.user
    if user.is_authenticated and requests_active(user):
        day = timezone.localdate()
        count = len(waiting_for_cached(user, day)) if may_decide(user, day) else 0
        nav = {"show": count > 0 or access.can_view(user), "count": count}
    request._leave_requests_nav = nav
    return nav
