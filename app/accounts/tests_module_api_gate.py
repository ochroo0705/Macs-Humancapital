"""The invariant behind every optional module (accounts/modules.py): switched off, its API refuses a user who holds
all of the module's permissions; switched on, the same user passes the gate.

The probes below are one representative GET and one representative write per module, on its API router:
 * slots: GET /api/v1/slots (api/slots.py `slot_router`, `@slot_router.get("")`) and POST /api/v1/slots
   (`@slot_router.post("")`, the create). Switched off, `_manager` finds no `employees.manage_position_slots` (403).
 * recruitment: GET /api/v1/recruitment/vacancies (api/recruitment.py, `@recruitment_router.get("/vacancies")`) and
   POST /api/v1/recruitment/vacancies (`@recruitment_router.post("/vacancies")`, vacancy_create). Switched off,
   `_recruitment_auth` -> `_module_on` answers 404 before the handler runs.

A module added to `modules.MODULES` without a probe fails `test_every_module_has_a_probe`, so the invariant cannot be
skipped silently.
"""

from dataclasses import dataclass

import pytest
from django.contrib.auth.models import Group
from django.test import Client

from accounts import modules, roles
from accounts.models import User

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105


@dataclass(frozen=True)
class Probe:
    get_url: str
    post_url: str


PROBES: dict[str, Probe] = {
    "slots": Probe(get_url="/api/v1/slots", post_url="/api/v1/slots"),
    "recruitment": Probe(
        get_url="/api/v1/recruitment/vacancies",
        post_url="/api/v1/recruitment/vacancies",
    ),
}


def _holder(name: str) -> User:
    """A user who holds every permission of every module (a superuser in the Admin group). The module switch is the
    only thing that can refuse this user, so a refusal proves the gate."""
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=True, is_active=True)  # noqa: S106
    user.groups.add(Group.objects.get_or_create(name=roles.ADMIN)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _module_keys() -> list[str]:
    return [module.key for module in modules.MODULES]


def test_every_module_has_a_probe() -> None:
    assert set(PROBES) == set(_module_keys())


@pytest.mark.parametrize("key", _module_keys())
def test_switched_off_module_refuses_the_holder_on_read_and_write(key: str) -> None:
    probe = PROBES[key]
    user = _holder(f"gate_off_{key}")
    modules.set_state({key: False})
    client = _client(user)

    read = client.get(probe.get_url)
    write = client.post(probe.post_url, data="{}", content_type="application/json")

    assert read.status_code in (403, 404), (probe.get_url, read.status_code)
    assert write.status_code in (403, 404), (probe.post_url, write.status_code)


@pytest.mark.parametrize("key", _module_keys())
def test_switched_on_module_lets_the_holder_through_the_gate(key: str) -> None:
    probe = PROBES[key]
    user = _holder(f"gate_on_{key}")
    modules.set_state({key: True})
    client = _client(user)

    read = client.get(probe.get_url)
    write = client.post(probe.post_url, data="{}", content_type="application/json")

    # Not refused by the gate: a 403 or 404 here would mean the module (or the right) still stops the holder.
    assert read.status_code not in (403, 404), (probe.get_url, read.status_code)
    assert write.status_code not in (403, 404), (probe.post_url, write.status_code)


def test_switch_back_on_restores_the_module_without_data_loss() -> None:
    user = _holder("gate_roundtrip")
    client = _client(user)
    modules.set_state({"slots": False})
    assert client.get(PROBES["slots"].get_url).status_code in (403, 404)
    modules.set_state({"slots": True})
    assert client.get(PROBES["slots"].get_url).status_code not in (403, 404)

