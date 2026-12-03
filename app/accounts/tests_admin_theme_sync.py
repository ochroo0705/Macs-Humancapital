"""The Django admin shares the app's theme choice (step 7g): the sync script is loaded before Alpine starts."""

from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class AdminThemeSyncWiring(SimpleTestCase):
    def test_script_is_first_in_unfold_scripts_and_exists(self):
        scripts = [make(None) for make in settings.UNFOLD["SCRIPTS"]]
        self.assertIn("admin_theme_sync", scripts[0])
        path = Path(settings.BASE_DIR) / "static" / "js" / "admin_theme_sync.js"
        self.assertTrue(path.exists())
