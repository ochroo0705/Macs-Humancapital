"""The help entries and palette rows that open a React admin screen (/admin-app/...).

Django serves no page for these screens (the test client gets the SPA shell or a 404), so test_reach cannot read their
labels. This test checks the two things that can be checked from Python:

1. every such address matches a React route of web/src/App.tsx (the /admin-app/ Route paths) and names a model the admin panel registers;
2. every label of the entry is written in the admin screens' source (web/src/screens/admin/**/*.tsx), unless EXEMPT
   lists it with the reason.
"""

import re
from pathlib import Path

import pytest
from adminpanel.registry import BESPOKE, REVIEW, SPECS
from config import paths
from employees import palette

from assistant.entries import ENTRIES

REPO = Path(__file__).resolve().parents[3]
APP_ROOT = REPO / "app"
APP_FILE = REPO / "web" / "src" / "App.tsx"
ROUTE_PATH_RE = re.compile(r'<Route\s+path="(/admin-app/[^"]*)"')
ADMIN_SCREENS = REPO / "web" / "src" / "screens" / "admin"

# (entry key, label) -> (Python file under app/ that writes the label, reason). The admin screen gets these labels from
# the API, which takes them from the Python form, model or registry, so the label is checked in that file instead.
EXEMPT: dict[tuple[str, str], tuple[str, str]] = {
    ("checklist.templates", "Шууд удирдлага"): (
        "checklists/forms.py",
        "field label of the checklist template form, sent to the screen by the API",
    ),
    ("settings.company", "Тушаал шаардах өөрчлөлтүүд"): (
        "employees/company_form.py",
        "field label of the company settings form, sent to the screen by the API",
    ),
    ("settings.company", "Орон тоогоор хязгаарлах"): (
        "employees/models.py",
        "verbose name of CompanySettings.enforce_position_slots, sent to the screen by the API",
    ),
    ("settings.recruitment", "Ажилд авах тохиргоо"): (
        "adminpanel/registry.py",
        "screen title: the registry label of recruitment-settings",
    ),
    ("settings.assistant", "Туслахын асуултууд"): (
        "adminpanel/registry.py",
        "screen title: the registry label of help-questions",
    ),
}


def _react_route_patterns() -> list[re.Pattern[str]]:
    """One regex per /admin-app/ <Route path="..."> in web/src/App.tsx. A :param segment matches one path part; the
    trailing slash is part of each route path, so it is required in the address too."""
    text = APP_FILE.read_text(encoding="utf-8")
    route_paths = ROUTE_PATH_RE.findall(text)
    assert route_paths, "no /admin-app/ routes found in App.tsx"
    patterns = []
    for route_path in route_paths:
        body = "/".join("[^/]+" if part.startswith(":") else re.escape(part) for part in route_path.split("/"))
        patterns.append(re.compile("^" + body + "$"))
    return patterns


def _known_slugs() -> set[str]:
    return {spec.slug for spec in [*SPECS.values(), *REVIEW.values(), *BESPOKE.values()]}


def _admin_entries() -> list[tuple[str, str, tuple[str, ...]]]:
    """(entry key, address, labels) of the static help entries that open an admin screen."""
    return [(e.key, e.url(), e.labels) for e in ENTRIES if e.url().startswith("/admin-app/")]


# Admin addresses built at run time (the checklist and order template entries need a row, so they are not in ENTRIES).
RUNTIME_ADDRESSES = [
    paths.admin_app("checklist-templates", 3),
    paths.admin_app("order-templates", 5),
    paths.admin_home(),
]


def _admin_screen_text() -> str:
    files = sorted(p for p in ADMIN_SCREENS.rglob("*.tsx") if not p.name.endswith(".test.tsx"))
    assert files, "no admin screen sources found"
    return "\n".join(p.read_text(encoding="utf-8") for p in files)


def test_admin_entries_exist() -> None:
    # Guard against the collection silently finding nothing: the admin settings entries must be there.
    keys = {key for key, _, _ in _admin_entries()}
    assert {"settings.users", "settings.company", "settings.recruitment", "settings.assistant"} <= keys


def test_every_admin_address_is_a_react_route_for_a_registered_model() -> None:
    patterns = _react_route_patterns()
    slugs = _known_slugs()
    addresses = [(key, url) for key, url, _ in _admin_entries()] + [("runtime", url) for url in RUNTIME_ADDRESSES]
    addresses.append(("palette:admin", palette._url("admin-app:home")))
    problems = []
    for key, url in addresses:
        if not any(pattern.match(url) for pattern in patterns):
            problems.append(f"{key}: {url} is not a React route")
            continue
        if url == paths.admin_home():
            continue  # the admin home has no model slug
        slug = url.split("/")[2]
        if slug not in slugs:
            problems.append(f"{key}: slug {slug!r} is not in the admin registry")
    assert problems == []


@pytest.mark.parametrize(("key", "url", "labels"), _admin_entries(), ids=[key for key, _, _ in _admin_entries()])
def test_admin_entry_labels_are_on_the_admin_screens(key: str, url: str, labels: tuple[str, ...]) -> None:
    text = _admin_screen_text()
    missing = []
    for label in labels:
        if label in text:
            continue
        if (key, label) not in EXEMPT:
            missing.append(label)
            continue
        source, _reason = EXEMPT[(key, label)]
        assert label in (APP_ROOT / source).read_text(encoding="utf-8"), f"{key}: {label!r} is not in app/{source}"
    assert missing == [], f"{key} ({url}): labels not written in web/src/screens/admin: {missing}"
