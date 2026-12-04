"""Start-up version report: start_report and the AppConfig.ready wiring. No network, no real sleeping."""

import logging
import sys
import threading
from collections.abc import Mapping
from typing import Any

import pytest
from django.apps import apps
from django.conf import settings

from api import version_report
from api.meta import API_VERSION

TOKEN = "tok-5d1e9b3a7c2f4e80"  # noqa: S105 (fake test token)
REGISTRY = "https://gw.example.org"


def _env(**overrides: str) -> dict[str, str]:
    env = {
        "HC_REPORT_VERSION_ON_START": "1",
        "HC_REGISTRY_URL": REGISTRY,
        "HC_TENANT_SLUG": "acme",
        "HC_TENANT_TOKEN": TOKEN,
    }
    env.update(overrides)
    return env


class _Recorder:
    """An injected sender that records its calls and answers the given statuses in turn."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.calls: list[tuple[Any, ...]] = []

    def __call__(self, *args: Any) -> int:
        self.calls.append(args)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, BaseException):
            raise answer
        return int(answer)


def _sleep_recorder() -> tuple[list[float], Any]:
    waits: list[float] = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)

    return waits, sleep


def _join(thread: threading.Thread | None) -> None:
    assert thread is not None
    thread.join(timeout=5)
    assert not thread.is_alive()


def test_start_report_disabled_by_default() -> None:
    sender = _Recorder(204)
    waits, sleep = _sleep_recorder()
    thread = version_report.start_report({}, sender=sender, sleep=sleep)
    assert thread is None
    assert sender.calls == []
    assert waits == []


def test_start_report_needs_all_values() -> None:
    for missing in ("HC_REGISTRY_URL", "HC_TENANT_SLUG", "HC_TENANT_TOKEN"):
        env = _env()
        del env[missing]
        sender = _Recorder(204)
        assert version_report.start_report(env, sender=sender, sleep=lambda _s: None) is None, missing
        assert sender.calls == [], missing

    flag_off = _env(HC_REPORT_VERSION_ON_START="0")
    assert version_report.start_report(flag_off, sender=_Recorder(204), sleep=lambda _s: None) is None


def test_start_report_retries_then_gives_up(caplog: pytest.LogCaptureFixture) -> None:
    sender = _Recorder(RuntimeError("network down"))
    waits, sleep = _sleep_recorder()
    thread = version_report.start_report(_env(), sender=sender, sleep=sleep)

    assert thread is not None
    assert thread.daemon is True
    _join(thread)
    assert waits == [2, 4, 8]
    assert len(sender.calls) == 4
    assert all(call[0] == REGISTRY and call[1] == "acme" for call in sender.calls)


def test_start_report_success_on_204_stops_retrying() -> None:
    sender = _Recorder(204)
    waits, sleep = _sleep_recorder()
    thread = version_report.start_report(_env(), sender=sender, sleep=sleep)
    _join(thread)
    assert len(sender.calls) == 1
    assert waits == []
    _url, slug, token, backend_version, api_version = sender.calls[0]
    assert slug == "acme"
    assert token == TOKEN
    assert backend_version == settings.HC_BACKEND_VERSION
    assert api_version == API_VERSION


def test_start_report_never_logs_token(capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    # The sender's exception text carries the token; only its class name may reach the log.
    sender = _Recorder(RuntimeError(f"refused for {TOKEN}"), 500)
    waits, sleep = _sleep_recorder()
    thread = version_report.start_report(_env(), sender=sender, sleep=sleep)
    _join(thread)
    captured = capsys.readouterr()
    assert TOKEN not in captured.out + captured.err
    assert TOKEN not in caplog.text
    assert "RuntimeError" in caplog.text
    assert "500" in caplog.text


def test_ready_does_not_start_in_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Mapping[str, str]] = []
    monkeypatch.setattr(version_report, "start_report", lambda env, **_kw: calls.append(env))
    for key, value in _env().items():
        monkeypatch.setenv(key, value)

    apps.get_app_config("api").ready()

    assert calls == []
    assert version_report.should_start_on_ready(["manage.py", "runserver"], {}, {"RUN_MAIN": "true"}) is True
    assert version_report.should_start_on_ready(["manage.py", "runserver"], sys.modules, {}) is False
    for command in ("migrate", "makemigrations", "test", "collectstatic", "check", "shell", "hc_tenant_setup"):
        assert version_report.should_start_on_ready(["manage.py", command], {}, {}) is False, command


def test_ready_skips_runserver_autoreload_parent() -> None:
    argv = ["manage.py", "runserver"]
    # The parent of the autoreloader has no RUN_MAIN; the child process does (and starts the report).
    assert version_report.should_start_on_ready(argv, {}, {}) is False
    assert version_report.should_start_on_ready(argv, {}, {"RUN_MAIN": "true"}) is True
    assert version_report.should_start_on_ready([*argv, "--noreload"], {}, {}) is True
    assert version_report.should_start_on_ready(["manage.py", "migrate"], {}, {"RUN_MAIN": "true"}) is False


def test_start_report_refuses_invalid_registry_url_synchronously(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    sender = _Recorder(204)
    url = "http://gw.example.org"  # plain http to a remote host is refused
    thread = version_report.start_report(_env(HC_REGISTRY_URL=url), sender=sender, sleep=lambda _s: None)
    assert thread is None
    assert sender.calls == []
    assert "version report skipped: invalid registry URL" in caplog.text
    assert url not in caplog.text


def test_start_report_refuses_invalid_backend_version_synchronously(
    settings: Any, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING)
    settings.HC_BACKEND_VERSION = "bad\x01version"
    sender = _Recorder(204)
    thread = version_report.start_report(_env(), sender=sender, sleep=lambda _s: None)
    assert thread is None
    assert sender.calls == []
    assert "version report skipped: invalid backend version" in caplog.text
