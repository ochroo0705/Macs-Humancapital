"""No live code builds a Django admin address (Django UI retirement, P4).

The React admin screens (/admin-app/<slug>/) replace every Django admin page. A Django admin address in live code would
send a visitor back to the old site, so this test fails on one. It looks for:

- reverse("admin:..."), reverse_lazy("admin:..."), redirect("admin:...") and url_name="admin:..." in Python (an f-string
  built from the app and model name counts too);
- {% url 'admin:...' %} in HTML templates;
- a literal "/admin/" address in Python or HTML.

No file is exempt: the Django admin templates were deleted in P4 (Task 5b). Tests and retirement_inventory are skipped.
"""

import re
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]

# A Django admin name: reverse/reverse_lazy/redirect with "admin:" (letter or "{" for an f-string), or url_name=.
ADMIN_REVERSE = re.compile(
    r"""(?:reverse|reverse_lazy|redirect)\(\s*f?["']admin:[a-zA-Z{]|url_name\s*=\s*["']admin:[a-zA-Z{]"""
)
ADMIN_TEMPLATE_URL = re.compile(r"""\{%\s*url\s+['"]admin:""")
LITERAL_ADMIN_PATH = re.compile(r"""["']/admin/""")

# Files exempt from the reverse and template checks. None left: the leftover admin templates are deleted (P4, 5b).
EXEMPT_FILES: set[Path] = set()

# Files whose literal "/admin/" string is exempt. None left: the Django admin is gone.
LITERAL_EXEMPT_FILES: set[Path] = set()

TEST_MODULE = re.compile(r"^(test_.*|tests.*|conftest)\.py$")


def _is_exempt_location(path: Path) -> bool:
    parts = path.relative_to(APP_ROOT).parts
    if "tests" in parts or "retirement_inventory" in parts or "__pycache__" in parts:
        return True
    return path.suffix == ".py" and TEST_MODULE.match(path.name) is not None


def _hits(path: Path, text: str) -> list[str]:
    found: list[str] = []
    patterns: list[re.Pattern[str]] = []
    if path not in EXEMPT_FILES:
        if path.suffix == ".py":
            patterns.append(ADMIN_REVERSE)
        if path.suffix == ".html":
            patterns.append(ADMIN_TEMPLATE_URL)
    if path not in LITERAL_EXEMPT_FILES:
        patterns.append(LITERAL_ADMIN_PATH)
    for pattern in patterns:
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            found.append(f"{path.relative_to(APP_ROOT).as_posix()}:{line}")
    return found


def test_no_admin_addresses_in_live_code() -> None:
    offenders: list[str] = []
    for path in sorted(APP_ROOT.rglob("*")):
        if path.suffix not in (".py", ".html") or _is_exempt_location(path):
            continue
        offenders.extend(_hits(path, path.read_text(encoding="utf-8")))
    assert offenders == [], "Django admin addresses left in live code (use config.paths.admin_app):\n" + "\n".join(
        offenders
    )


def test_guard_patterns_catch_each_form() -> None:
    # Positive controls: the guard must notice each form it claims to check.
    assert ADMIN_REVERSE.search('reverse("admin:index")')
    assert ADMIN_REVERSE.search('reverse(f"admin:{x}")')
    assert ADMIN_REVERSE.search('redirect("admin:index")')
    assert ADMIN_REVERSE.search('url_name="admin:users"')
    assert not ADMIN_REVERSE.search('reverse("employees:list")')
    assert ADMIN_TEMPLATE_URL.search("{% url 'admin:login' %}")
    assert LITERAL_ADMIN_PATH.search('href="/admin/x/"')
    assert not LITERAL_ADMIN_PATH.search('href="/admin-app/x/"')
