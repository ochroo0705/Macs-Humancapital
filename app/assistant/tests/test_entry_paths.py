"""URL_BUILDERS: each config/paths.py twin gives the reverse() address; every catalogue name is covered."""

from django.urls import reverse

from assistant.entries import ENTRIES
from assistant.entry import URL_BUILDERS

# Positional args the catalogue passes to the mapped names that take one.
SAMPLE_ARGS: dict[str, tuple[object, ...]] = {
    "employees:detail": (7,),
    "reports:report": ("staff-list",),
}

# Catalogue URL names with no config/paths.py twin yet: Django-only, still resolved by reverse().
DJANGO_ONLY = {
    "employees:import",
    "leave:add",
    "leave:balances",
    "leave:holidays",
    "leave:request_new",
    "password_change",
    "recruitment:vacancy_add",
}


def test_every_mapped_name_gives_the_reverse_address() -> None:
    for url_name, builder in URL_BUILDERS.items():
        if url_name == "employees:list":
            # Documented exception: the people list is the staff-list report now. reverse() gives the Django redirect
            # address /employees/, which sends the viewer there; the entry links straight to the report.
            assert builder() == "/reports/staff-list/"
            continue
        args = SAMPLE_ARGS.get(url_name, ())
        assert builder(*args) == reverse(url_name, args=args), url_name


def test_every_catalogue_url_name_is_mapped_or_django_only() -> None:
    # An entry with a ready `path` (the React admin screens) has no URL name to map.
    names = {entry.url_name for entry in ENTRIES if not entry.path}
    unmapped = {n for n in names if n not in URL_BUILDERS and n not in DJANGO_ONLY}
    assert unmapped == set()


def test_django_only_names_are_not_mapped() -> None:
    assert DJANGO_ONLY.isdisjoint(URL_BUILDERS)
