"""Copy the old django_admin_log rows into the admin panel's audit table (AdminAction).

For a database whose 0002_copy_logentry migration ran before the copy could read the raw table. Idempotent: rows that
were copied already are skipped, so running it again copies 0 rows.
"""

from typing import Any

from django.apps import apps
from django.core.management.base import BaseCommand

from adminpanel.logentry_copy import copy_logentries


class Command(BaseCommand):
    help = "Copy the rows of the old django_admin_log table into the admin panel's audit table (safe to run again)."

    def handle(self, *args: Any, **options: Any) -> None:
        copied = copy_logentries(apps, None)
        self.stdout.write(f"Copied {copied} admin log row(s) into the admin panel's audit table.")
