import logging
import os
import sys

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class ApiConfig(AppConfig):
    name = "api"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        # Start-up version report (api/version_report.py). Never lets an error reach Django start.
        try:
            from api import version_report

            if version_report.should_start_on_ready(sys.argv, sys.modules, os.environ):
                version_report.start_report(os.environ)
        except Exception as exc:
            logger.warning("version report not started: %s", type(exc).__name__)
