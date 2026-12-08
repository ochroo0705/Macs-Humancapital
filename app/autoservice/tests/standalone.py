"""pytest plugin for running the autoservice tests with config.settings_autoservice and --noconftest.

The repository's conftest cannot load there (it needs the HR apps), and it is what keeps the sign-in counters in
memory during tests. This does the same: every test gets a fresh in-memory "throttle" cache, so no test sees
another's failed sign-ins and a test run never touches the real counters in the file cache.

    python -m pytest autoservice --ds=config.settings_autoservice --noconftest -p autoservice.tests.standalone
"""

import pytest
from django.core.cache import caches
from pytest_django.fixtures import SettingsWrapper


@pytest.fixture(autouse=True)
def _throttle_in_memory(settings: SettingsWrapper) -> None:
    settings.CACHES = {
        **settings.CACHES,
        "throttle": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "autoservice-tests"},
    }
    caches["throttle"].clear()  # locmem storage is per process and name: start each test empty (never the file cache)


@pytest.fixture(autouse=True)
def _rights_not_enforced(settings: SettingsWrapper) -> None:
    """Route tests issue tokens without the desktop rights and have no database to read them from, so the rights are
    not enforced unless a test turns them on (settings.AUTOSERVICE_ENFORCE_RIGHTS = True, as tests/test_guard.py)."""
    settings.AUTOSERVICE_ENFORCE_RIGHTS = False
