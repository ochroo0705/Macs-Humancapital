"""Entry point: PYTHONPATH=app PUBLIC_WELCOME=true .venv\\Scripts\\python.exe -m retirement_inventory"""

import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from retirement_inventory.report import main  # noqa: E402

if __name__ == "__main__":
    main()
