"""Session notes shown once on the next page: the MACS number-clash warning and the one-time login.

Moved here from employees/views.py; the views import these names back.
"""

from django.http import HttpRequest

from employees.models import HrOrder
from employees.services import orders

ORDER_WARNING_KEY = "order_warning"  # session: MACS number clash, shown once on the employee page
ONE_TIME_LOGIN_KEY = "one_time_login"  # session key: {employee, username, password} shown once on the detail page


def remember_warning(request: HttpRequest, order: HrOrder | None) -> None:
    """Keep the MACS number-clash note for the next employee page (the pop-up closes with a refresh)."""
    if order is None or not order.number or order.date is None:
        return
    text = orders.legacy_clash_warning(order.number, order.date, order.command_id)
    if text:
        request.session[ORDER_WARNING_KEY] = text
