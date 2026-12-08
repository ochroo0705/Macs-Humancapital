import os
import subprocess
import sys

from django.conf import settings

def test_debug_is_off_by_default() -> None:
    """Production safety: with no DJANGO_DEBUG the code default is DEBUG off. A child process imports config.settings
    with the .env reader turned off (the developer's .env sets DJANGO_DEBUG=true), so this process is not touched."""
    code = (
        "import environ; environ.Env.read_env = lambda *a, **k: None\n"
        "import config.settings as s\n"
        "print(s.DEBUG)"
    )
    env = {k: v for k, v in os.environ.items() if k != "DJANGO_DEBUG"}
    env["PYTHONPATH"] = str(settings.BASE_DIR)
    # Fixed argv (this interpreter, a literal snippet): no untrusted input reaches the command.
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)  # noqa: S603
    assert result.stdout.strip() == "False"

