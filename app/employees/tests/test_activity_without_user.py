"""History lines written without a user (the D-083 data migration numbers old orders with `by=None`) must render."""

from django.template.loader import render_to_string
from django.utils import timezone

from employees.models import ActivityEntry


def test_entry_without_user_renders_as_system() -> None:
    entry = ActivityEntry(by=None, message="тест", at=timezone.now())
    today = timezone.localdate()
    html = render_to_string("employees/_activity_entries.html", {"activity": [entry], "prev_day": "", "today": today})
    assert "Систем" in html
