"""Start-up version report: tell the gateway registry this tenant's versions when the server starts.

``start_report`` is called from ``ApiConfig.ready``. It only starts a daemon thread, so Django start
never waits for the network. The thread never raises into the caller, and it logs the slug and the HTTP
status only: never the token and never an exception's text (its class name at most).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from api.tenant_setup import registry_endpoint, report_version, validate_backend_version

logger = logging.getLogger(__name__)

ENABLE_VAR = "HC_REPORT_VERSION_ON_START"
REGISTRY_VAR = "HC_REGISTRY_URL"
SLUG_VAR = "HC_TENANT_SLUG"
TOKEN_VAR = "HC_TENANT_TOKEN"  # noqa: S105 (the name of an environment variable, not a secret)
ACCEPTED = 204
RETRY_WAITS: tuple[float, ...] = (2, 4, 8)  # seconds before attempts 2, 3 and 4
# Commands that never report: they are short-lived, or they report themselves (hc_tenant_setup).
SKIP_COMMANDS = frozenset({"migrate", "makemigrations", "test", "collectstatic", "check", "shell", "hc_tenant_setup"})

Sender = Callable[[str, str, str, str, int], int]


def should_start_on_ready(argv: Sequence[str], loaded_modules: Mapping[str, Any], environ: Mapping[str, str]) -> bool:
    """False under pytest, for the management commands in SKIP_COMMANDS, and in the runserver autoreload
    parent (the child process, with RUN_MAIN=true, starts the report instead). True otherwise."""
    if "pytest" in loaded_modules:
        return False
    if any(arg in SKIP_COMMANDS for arg in argv):
        return False
    if "runserver" in argv and "--noreload" not in argv and environ.get("RUN_MAIN") != "true":
        return False
    return True


def start_report(
    env: Mapping[str, str],
    *,
    sender: Sender = report_version,
    sleep: Callable[[float], Any] = time.sleep,
) -> threading.Thread | None:
    """Start the report thread if it is enabled and every value is set; otherwise return None.

    The thread calls ``sender(registry_url, slug, token, backend_version, api_version)`` up to four
    times, waiting 2, 4 and 8 seconds between attempts. It stops at the first 204.
    """
    if env.get(ENABLE_VAR, "") != "1":
        return None
    registry_url = env.get(REGISTRY_VAR, "").strip()
    slug = env.get(SLUG_VAR, "").strip()
    token = env.get(TOKEN_VAR, "")
    if not (registry_url and slug and token):
        return None
    try:
        registry_endpoint(registry_url)
    except ValueError:
        logger.warning("version report skipped: invalid registry URL")
        return None
    try:
        from django.conf import settings

        from api.meta import API_VERSION

        backend_version = str(getattr(settings, "HC_BACKEND_VERSION", "unknown"))
        validate_backend_version(backend_version)
    except ValueError:
        logger.warning("version report skipped: invalid backend version")
        return None
    except Exception as exc:
        logger.warning("version report not started: %s", type(exc).__name__)
        return None
    thread = threading.Thread(
        target=_run,
        args=(sender, sleep, registry_url, slug, token, backend_version, API_VERSION),
        name="hc-version-report",
        daemon=True,
    )
    thread.start()
    return thread


def _run(
    sender: Sender,
    sleep: Callable[[float], Any],
    registry_url: str,
    slug: str,
    token: str,
    backend_version: str,
    api_version: int,
) -> None:
    attempts = len(RETRY_WAITS) + 1
    try:
        for attempt in range(1, attempts + 1):
            try:
                status = sender(registry_url, slug, token, backend_version, api_version)
            except Exception as exc:
                logger.warning(
                    "version report for tenant %s failed (attempt %d of %d): %s",
                    slug,
                    attempt,
                    attempts,
                    type(exc).__name__,
                )
            else:
                if status == ACCEPTED:
                    logger.info("version report for tenant %s accepted", slug)
                    return
                logger.warning(
                    "version report for tenant %s answered HTTP %s (attempt %d of %d)",
                    slug,
                    status,
                    attempt,
                    attempts,
                )
            if attempt <= len(RETRY_WAITS):
                sleep(RETRY_WAITS[attempt - 1])
        logger.warning("version report for tenant %s given up after %d attempts", slug, attempts)
    except Exception as exc:
        logger.warning("version report for tenant %s stopped: %s", slug, type(exc).__name__)
