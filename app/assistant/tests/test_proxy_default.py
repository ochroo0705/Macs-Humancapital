"""With AI_PROXY_URL set and no ASSISTANT_PROVIDER, the proxy is the default provider and model (config.settings)."""

import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[2]


def _settings(**env: str) -> str:
    import os

    code = (
        "import environ;environ.Env.read_env=staticmethod(lambda *a,**k:None);import os;"
        "os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings');"
        "from django.conf import settings;print(settings.ASSISTANT_PROVIDER,settings.ASSISTANT_MODEL)"
    )
    base = {k: v for k, v in os.environ.items() if not k.startswith(("ASSISTANT_", "AI_PROXY"))}
    out = subprocess.run(  # noqa: S603 - fixed argv, our own interpreter
        [sys.executable, "-c", code], cwd=APP, env={**base, **env}, capture_output=True, text=True
    )
    return out.stdout.strip().splitlines()[-1] if out.stdout.strip() else out.stderr[-300:]


def test_proxy_is_default_when_url_set() -> None:
    assert _settings(AI_PROXY_URL="http://p.example") == "proxy hc-default"


def test_explicit_provider_wins() -> None:
    assert _settings(AI_PROXY_URL="http://p.example", ASSISTANT_PROVIDER="claude", ASSISTANT_MODEL="m") == "claude m"
