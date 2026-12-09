"""How a login is named on the admin screens.

The account's own first and last name are only a copy made when the login was created, so they drift when HR renames
the employee. When the login is linked to an employee (EmployeeExt.user), the employee's current name is shown; the
account's own name is only the fallback for a login with no employee (a super admin, a service login).
"""

from typing import Any


def linked_employee(user: Any) -> Any:
    """The employee this login belongs to, or None. The reverse one-to-one raises when there is no link."""
    ext = getattr(user, "employee_ext", None)
    return ext.employee if ext is not None else None


def login_display_name(user: Any) -> str:
    """The linked employee's current name, else the account's own name, else an empty string."""
    employee = linked_employee(user)
    if employee is not None and employee.full_name:
        return str(employee.full_name)
    return str(user.get_full_name())
