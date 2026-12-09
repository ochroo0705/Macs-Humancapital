"""URL_BUILDERS: each config/paths.py builder gives the reverse() address (or the React address it replaced); every
catalogue name is covered."""

from django.urls import reverse

from assistant.entries import ENTRIES
from assistant.entry import URL_BUILDERS

# Positional args the catalogue passes to the mapped names that take one.
SAMPLE_ARGS: dict[str, tuple[object, ...]] = {
    "employees:detail": (7,),
    "reports:report": ("staff-list",),
}

# Catalogue URL names whose Django address was replaced by a React address (P5 Task 1): the React path each builds.
# A pop-up is a paths.popup address (the home screen with ?popup=<key>).
REACT_REPLACED = {
    "checklists:mine": "/checklists/mine/",
    "employees:add": "/employees/new/",
    "employees:detail": "/employees/7/",  # with its pk, as SAMPLE_ARGS gives
    "employees:import": "/employees/import/",
    "employees:orders": "/employees/orders/",
    "employees:selfforms": "/employees/self-forms/",  # the self-form screens went React with P5 stage 11b
    "employees:slots": "/employees/slots/",  # the position-slot screen went React with P5 stage 11b
    "me": "/me/",  # the My page went React with P5 stage 11b
    "employees:today": "/employees/today/",
    "leave:add": "/?popup=leave_add",
    "leave:calendar": "/leave/calendar/",
    "leave:balances": "/leave/balances/",
    "leave:holidays": "/leave/holidays/",
    "leave:list": "/leave/",
    "leave:request_new": "/?popup=leave_request",
    "leave:requests": "/leave/requests/",
    "leave:settings": "/leave/settings/",
    "lists:index": "/lists/",
    "lists:meaning": "/lists/meaning/",
    "logs:employee": "/logs/",
    "logs:system": "/logs/system/",
    "password_change": "/password/change",
    "reports:catalogue": "/reports/",
    "reports:report": "/reports/staff-list/",  # with its key, as SAMPLE_ARGS gives
    "recruitment:vacancies": "/recruitment/",
    "recruitment:vacancy_add": "/?popup=vacancy_add",
}


def test_every_mapped_name_gives_the_reverse_address() -> None:
    for url_name, builder in URL_BUILDERS.items():
        if url_name == "employees:list":
            # Documented exception: the people list is the staff-list report now. reverse() gives the Django redirect
            # address /employees/, which sends the viewer there; the entry links straight to the report.
            assert builder() == "/reports/staff-list/"
            continue
        if url_name in REACT_REPLACED:
            assert builder(*SAMPLE_ARGS.get(url_name, ())) == REACT_REPLACED[url_name], url_name
            continue
        args = SAMPLE_ARGS.get(url_name, ())
        assert builder(*args) == reverse(url_name, args=args), url_name


def test_every_catalogue_url_name_is_mapped_or_django_only() -> None:
    # An entry with a ready `path` (the React admin screens) has no URL name to map.
    names = {entry.url_name for entry in ENTRIES if not entry.path}
    unmapped = {n for n in names if n not in URL_BUILDERS}
    assert unmapped == set()
