"""
ASGI config for config project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/

When MCP_ENABLED is set, /api/mcp is served by the HR MCP app; everything else goes to Django.
"""

import os

from django.conf import settings
from django.core.asgi import get_asgi_application

from config.mcp_mount import build_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

django_application = get_asgi_application()

if settings.MCP_ENABLED:
    # Imported only now: hr_mcp imports models, which needs get_asgi_application() to have run django.setup().
    from hr_mcp.app import make_app

    mcp_factory = make_app
else:
    mcp_factory = None

application = build_application(django_application, mcp_factory)
