"""The desktop's Файл tab, the parts that mean something on a server (Source_Service car_main.dfm dxBarSettings).

- Нууц үг солих (ChngPass.pas, dm.pas:1549-1581 CheckPassword): old password = SECURITY.PASSW (both trimmed), new one
  at most 8 characters and confirmed, stored trimmed and in plain text as the desktop stores it. FPASS (the Firebird
  user's own password) is not touched.
- Програм түгжих (car_main.pas:1083-1087): the lock opens with the user's SECURITY.PASSW; the idle time before it locks
  itself is INFO.RECLAM_SEC when above 0, else 300 seconds (car_main.dfm AdvLockApp1, car_main.pas:1377-1380).
- Хэрэглэгчийн эрх өөрчлөх (UserList.pas, ChngRght.pas ChangeUserRght): SECURITY rows but SYSDBA, and RGHT_SERV built
  from the dialog's choices. The desktop also runs Firebird GRANT / REVOKE scripts for the user and creates or drops the
  Firebird user when it adds or deletes one; those are database-server accounts, so the web neither adds nor deletes
  users and only rewrites RGHT_SERV.

Desktop-only and not here: Файл нээх (picks a local .ib / .gdb file), the INI list of databases.
"""

from typing import Any

from django.db import DatabaseError, connection

from autoservice import passwords, rights

PASS_MAX = 8  # dm.pas:1567
DEFAULT_LOCK_SECONDS = 300  # car_main.dfm AdvLockApp1.IdleSeconds

# dm.pas:1556-1575 and ChngPass.pas:90-107, in the order the desktop checks them.
OLD_EMPTY = "Нууц үг хоосон байна!"
NEW_EMPTY = "Шинэ нууц үг хоосон байна!"
NEW_LONG = "Нууц үгийн урт 8 тэмдэгтээс хэтэрч болохгүй!"
CONFIRM_EMPTY = "Баталсан нууц үг хоосон байна!"
CONFIRM_WRONG = "Баталсан нууц үг буруу!"
OLD_WRONG = "Хуучин нууц үг буруу байна"
CHANGED = "Нууц үгийг амжилттай өөрчиллөө."
LOCK_WRONG = "Нууц үг буруу байна"  # car_main.pas:1086


class AccountError(ValueError):
    """A request the desktop would refuse; the message is shown to the user."""


def check_new_password(old: str, new: str, confirm: str) -> str:
    """The new password to store, after the desktop's own checks (not the old one: that needs the database)."""
    old, new, confirm = old.strip(), new.strip(), confirm.strip()
    if not old:
        raise AccountError(OLD_EMPTY)
    if not new:
        raise AccountError(NEW_EMPTY)
    if len(new) > PASS_MAX:
        raise AccountError(NEW_LONG)
    if not confirm:
        raise AccountError(CONFIRM_EMPTY)
    if new != confirm:
        raise AccountError(CONFIRM_WRONG)
    return new


def stored_password(username: str) -> str | None:
    """SECURITY.PASSW of this user, None when there is no such user."""
    with connection.cursor() as c:
        c.execute("SELECT PASSW FROM SECURITY WHERE UPPER(USER_NAME) = UPPER(%s)", [username])
        row = c.fetchone()
    return None if row is None else str(row[0] or "")


def password_ok(username: str, given: str) -> bool:
    stored = stored_password(username)
    return stored is not None and passwords.matches(stored, given)


def set_password(username: str, new: str) -> bool:
    with connection.cursor() as c:
        c.execute("UPDATE SECURITY SET PASSW = %s WHERE UPPER(USER_NAME) = UPPER(%s)", [new, username])
        return bool(c.rowcount)


def lock_seconds() -> int:
    """Idle seconds before the program locks itself: INFO.RECLAM_SEC when above 0, else the desktop's 300."""
    try:
        with connection.cursor() as c:
            c.execute("SELECT RECLAM_SEC FROM INFO")
            row = c.fetchone()
    except (DatabaseError, RuntimeError):  # /me reports this and must keep answering (the web checks the session)
        return DEFAULT_LOCK_SECONDS
    value = int(row[0] or 0) if row else 0
    return value if value > 0 else DEFAULT_LOCK_SECONDS


# ---------- Хэрэглэгчийн эрх (ChngRght.pas) ----------

ROLES = ("all", "boss", "custom")
AGG_ROLES = {"accountant": rights.AGGREG_ACNT, "engineer": rights.AGGREG}
KUZOV_ROLES = {"accountant": rights.KUZOV_ACNT, "engineer": rights.KUZOV}
TELLER_ROLES = {"manager": rights.TELLER_MGR, "teller": rights.TELLER}

ASK_AGG = "Агрегатын нягтлан ба инженерийн аль нэгийг сонгоно уу"
ASK_KUZOV = "Кузовыг нягтлан ба инженерийн аль нэгийг сонгоно уу"
ASK_TELLER = "Теллерийн менежер ба теллерийн аль нэгийг сонгоно уу!"
NO_SYSDBA = "Энэ хэрэглэгчийн эрхийг өөрчлөх боломжгүй!"


def _pick(rights_serv: str, first: tuple[str, str], second: tuple[str, str]) -> str:
    """ChngRght.pas:475-495: the radio shows the first code when it is held, else the second, else nothing."""
    if rights.has(rights_serv, first[1]):
        return first[0]
    if rights.has(rights_serv, second[1]):
        return second[0]
    return ""


def describe(rights_serv: str) -> dict[str, Any]:
    """The dialog's state for a RGHT_SERV value (ChngRght.pas:466-497)."""
    rs = (rights_serv or "").strip()
    role = "all" if rights.has(rs, rights.ALL) else "boss" if rights.has(rs, rights.BOSS) else "custom"
    return {
        "role": role,
        "aggregate": _pick(rs, ("accountant", rights.AGGREG_ACNT), ("engineer", rights.AGGREG)),
        "body": _pick(rs, ("accountant", rights.KUZOV_ACNT), ("engineer", rights.KUZOV)),
        "teller": _pick(rs, ("manager", rights.TELLER_MGR), ("teller", rights.TELLER)),
    }


def build(choice: dict[str, Any]) -> str:
    """RGHT_SERV from the dialog's choices, as ChangeUserRght builds it (ChngRght.pas:311-338)."""
    role = choice.get("role") or "custom"
    if role not in ROLES:
        raise AccountError("Эрхийн төрөл буруу байна.")
    if role == "all":
        return (
            rights.ALL
            + rights.AGGREG
            + rights.AGGREG_ACNT
            + rights.KUZOV
            + rights.KUZOV_ACNT
            + rights.TELLER_MGR
            + rights.TELLER
        )
    if role == "boss":
        return rights.BOSS
    out = ""
    for key, table, message in (
        ("aggregate", AGG_ROLES, ASK_AGG),
        ("body", KUZOV_ROLES, ASK_KUZOV),
        ("teller", TELLER_ROLES, ASK_TELLER),
    ):
        value = choice.get(key) or ""
        if value == "":
            continue
        if value not in table:
            raise AccountError(message)
        out += table[value]
    return out


def users() -> list[dict[str, Any]]:
    """UserList.dfm: every SECURITY row but SYSDBA, by name (the password is never sent)."""
    with connection.cursor() as c:
        c.execute(
            "SELECT s.USER_NAME, s.RGHT_SERV, s.BRANCH_IDENT, b.DESCRIPTION, s.ENABLED, s.EXPDATE FROM SECURITY s "
            "LEFT JOIN BRANCH b ON b.BRANCH_ID = s.BRANCH_IDENT "
            "WHERE UPPER(s.USER_NAME) <> 'SYSDBA' ORDER BY s.USER_NAME"
        )
        rows = c.fetchall()
    out = []
    for name, serv, branch_id, branch, enabled, expdate in rows:
        rs = str(serv or "").strip()
        out.append(
            {
                "user_name": str(name).strip(),
                "rights_serv": rs,
                "branch_id": branch_id,
                "branch": str(branch or "").strip(),
                "enabled": str(enabled or "").strip().upper() == "T",
                "expdate": expdate.isoformat() if expdate else None,
                **describe(rs),
            }
        )
    return out


def set_rights(user_name: str, rights_serv: str) -> bool:
    """Store RGHT_SERV for one user. SYSDBA is refused (its rights are fixed, car_main.pas:1303)."""
    if user_name.strip().upper() == "SYSDBA":
        raise AccountError(NO_SYSDBA)
    with connection.cursor() as c:
        c.execute(
            "UPDATE SECURITY SET RGHT_SERV = %s WHERE UPPER(USER_NAME) = UPPER(%s)", [rights_serv or None, user_name]
        )
        return bool(c.rowcount)
