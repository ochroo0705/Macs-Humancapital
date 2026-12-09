"""Teller module (Теллер модуль) as the desktop keeps it (Source_Teller).

Teller codes (Teller_cod.pas): every SECURITY row, the login name read-only and SECURITY.USER_CODE editable. A
teller's talons and the teller report use that code in lower case (find_parts.pas CreateTalon, TellerReport.pas).
The desktop window has no insert, no delete and no check on the code; its grid only holds as much as the column
(10 characters).
"""

from typing import Any

from django.db import connection

from autoservice.views import clean

CODE_LEN = 10  # SECURITY.USER_CODE


class TellerError(ValueError):
    """A request the desktop would not take; the message is shown to the user."""


def clean_code(value: Any) -> str | None:
    """The code to store: trimmed, empty as NULL (a cleared grid cell), at most CODE_LEN characters."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise TellerError("Теллерийн код текст байх ёстой.")
    code = value.strip()
    if len(code) > CODE_LEN:
        raise TellerError(f"Теллерийн код {CODE_LEN} тэмдэгтээс урт байж болохгүй.")
    return code or None


def codes() -> list[dict[str, Any]]:
    """Teller_cod.pas qrySecurity: SELECT * FROM SECURITY, shown as USER_NAME and USER_CODE."""
    with connection.cursor() as c:
        c.execute("SELECT USER_NAME, USER_CODE FROM SECURITY ORDER BY USER_NAME")
        return [{"user_name": clean(n), "code": clean(code) or ""} for n, code in c.fetchall()]


def set_code(user_name: str, code: str | None) -> bool:
    """Store one user's code (the grid's post). False when there is no such user."""
    with connection.cursor() as c:
        c.execute("UPDATE SECURITY SET USER_CODE = %s WHERE USER_NAME = %s", [code, user_name])
        return bool(c.rowcount)
