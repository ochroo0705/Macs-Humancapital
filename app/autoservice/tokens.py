"""Bearer tokens for the Online Auto Service API.

A token is a signed, time-limited payload (django.core.signing). Nothing is stored in a database, so issuing
one never writes to the shared MACS tables. A token cannot be revoked before it expires; the lifetime is
settings.AUTOSERVICE_TOKEN_TTL seconds (default 12 hours).
"""

import time
from dataclasses import dataclass

from django.conf import settings
from django.core import signing

SALT = "autoservice.token.v1"
DEFAULT_TTL = 12 * 60 * 60


@dataclass(frozen=True)
class TokenUser:
    username: str
    rights: str
    expires_at: int  # seconds since the epoch
    # SECURITY.RGHT_SERV as the desktop applies it (rights.effective); None in a token issued before it was carried.
    rights_serv: str | None = None


def ttl() -> int:
    return int(getattr(settings, "AUTOSERVICE_TOKEN_TTL", DEFAULT_TTL))


def issue(username: str, rights: str, rights_serv: str | None = None) -> tuple[str, int]:
    """A signed token for this user and the time (epoch seconds) it stops working."""
    expires_at = int(time.time()) + ttl()
    data: dict[str, object] = {"u": username, "r": rights, "x": expires_at}
    if rights_serv is not None:
        data["s"] = rights_serv
    return signing.dumps(data, salt=SALT, compress=True), expires_at


def read(token: str) -> TokenUser | None:
    """The user a token was issued for, or None when it is forged, damaged or expired."""
    try:
        data = signing.loads(token, salt=SALT, max_age=ttl())
        serv = data.get("s")
        user = TokenUser(str(data["u"]), str(data["r"]), int(data["x"]), None if serv is None else str(serv))
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        return None
    return user if user.expires_at > time.time() else None


# --- the short-lived key that opens the Advanced settings --------------------------------------------------------
ADVANCED_SALT = "autoservice.advanced.v1"
ADVANCED_TTL = 10 * 60  # seconds: asking for the password again is the point of this key


def advanced_ttl() -> int:
    return int(getattr(settings, "AUTOSERVICE_ADVANCED_TTL", ADVANCED_TTL))


def issue_advanced(username: str) -> tuple[str, int]:
    """A key that proves `username` just typed their password; it works for them only, for a few minutes."""
    expires_at = int(time.time()) + advanced_ttl()
    return signing.dumps({"u": username, "x": expires_at}, salt=ADVANCED_SALT), expires_at


def read_advanced(token: str, username: str) -> bool:
    """True when `token` is a live Advanced key issued to this very user."""
    try:
        data = signing.loads(token, salt=ADVANCED_SALT, max_age=advanced_ttl())
        return str(data["u"]) == username and int(data["x"]) > time.time()
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        return False
