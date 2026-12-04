"""Django settings for MACS Human Capital. Secrets and per-machine values come from ../.env."""

from pathlib import Path
from typing import Any, cast

import django_stubs_ext
import environ
from django.core.exceptions import ImproperlyConfigured
from django.templatetags.static import static
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

django_stubs_ext.monkeypatch()  # lets admin/model classes take type parameters at runtime

BASE_DIR = Path(__file__).resolve().parent.parent
env = environ.Env(DJANGO_DEBUG=(bool, False))
environ.Env.read_env(BASE_DIR.parent / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])  # e.g. https://host.ts.net behind a tunnel
HC_BACKEND_VERSION = env.str("HC_BACKEND_VERSION", default="dev")  # shown by GET /api/v1/meta
# Help assistant (app/assistant). Provider: claude | deepseek | gemini | groq | empty (empty = off). The key lives in .env only.
ASSISTANT_PROVIDER = env.str("ASSISTANT_PROVIDER", default="")
ASSISTANT_API_KEY = env.str("ASSISTANT_API_KEY", default="")
ASSISTANT_MODEL = env.str("ASSISTANT_MODEL", default="")
ASSISTANT_TIMEOUT = env.int("ASSISTANT_TIMEOUT", default=15)  # seconds
ASSISTANT_EXAMPLES_PER_ENTRY = env.int("ASSISTANT_EXAMPLES_PER_ENTRY", default=10)  # learned examples sent per entry
ASSISTANT_NO_ENTRY_EXAMPLES = env.int("ASSISTANT_NO_ENTRY_EXAMPLES", default=10)  # learned "no entry" questions sent
ASSISTANT_SIMILARITY = env.float("ASSISTANT_SIMILARITY", default=0.8)  # how close a test must be to an example to clash
REPORTS_MIN_GROUP = env.int("REPORTS_MIN_GROUP", default=3)  # a chart/pivot money figure over fewer rows is hidden
# MCP server (app/sqlmcp, served by a separate process). Off by default; binds to localhost only.
MCP_ENABLED = env.bool("MCP_ENABLED", default=False)
MCP_BIND_HOST = env.str("MCP_BIND_HOST", default="127.0.0.1")
MCP_BIND_PORT = env.int("MCP_BIND_PORT", default=8765)
MCP_RATE_PER_MINUTE = env.int("MCP_RATE_PER_MINUTE", default=30)  # requests per token per minute
MCP_ALLOWED_HOSTS = env.list("MCP_ALLOWED_HOSTS", default=["127.0.0.1:*", "localhost:*"])  # Host header allow-list
# HUR (MACS state vehicle registry): the plate lookup of the Online Auto Service (app/autoservice/hur.py).
# Empty username/password/code = the lookup is off. The password lives in .env only.
HUR_URL = env.str("HUR_URL", default="https://hur.api.macs.mn/")
HUR_USERNAME = env.str("HUR_USERNAME", default="")
HUR_PASSWORD = env.str("HUR_PASSWORD", default="")
HUR_CODE = env.str("HUR_CODE", default="")
# Online Auto Service sign-in counters (app/autoservice/throttle.py). The web app's server (Next.js) sends the
# visitor's IP in X-Autoservice-Client-IP together with this shared secret in X-Autoservice-Proxy-Secret; only then is
# that IP counted. Empty = off: every web sign-in counts against the web server's own IP, so 20 wrong passwords from
# anyone lock all web users out for 15 minutes. Set the same value in the web app's .env.local.
AUTOSERVICE_PROXY_SECRET = env.str("AUTOSERVICE_PROXY_SECRET", default="")

INSTALLED_APPS = [
    "unfold",  # admin theme; must come before django.contrib.admin
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "config.apps.HRStaticFilesConfig",  # = django.contrib.staticfiles, see config/apps.py
    "django.contrib.postgres",
    "accounts",
    "macs",
    "employees",
    "leave",
    "checklists",
    "recruitment",
    "lists",
    "reports",
    "logs",
    "assistant",
    "hr_mcp",
    "api",
    "autoservice",  # Online Auto Service JSON API (/api/autoservice/), same process as the HR app
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.middleware.SecurityHeadersMiddleware",
    "employees.selfform.middleware.SelfFormHeadersMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "config.middleware.DefaultLanguageMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.middleware.AuditContextMiddleware",
    "employees.daily_sync.DailySyncMiddleware",
    "accounts.middleware.ForcePasswordChangeMiddleware",
    "accounts.modules.ModuleGateMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["accounts.backends.LengthCheckedModelBackend"]  # Firebird: over-long usernames (see backend)

AUTH_PASSWORD_VALIDATORS = [  # user decision 2026-10-15: 8+ characters with upper, lower and a digit
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "accounts.validators.CharacterClassesValidator"},
]

LANGUAGE_CODE = "mn"
LANGUAGES = [("mn", "Монгол"), ("en", "English")]
LOCALE_PATHS = [BASE_DIR / "locale"]  # compile with scripts/compile_messages.py
TIME_ZONE = "Asia/Ulaanbaatar"

# Database engine (firebird3-foundation plan, Task 10a). "postgres" = the MACS Human Capital database (default);
# "firebird" = the MACS Firebird 3 file (SQL dialect 1), where HR tables get the IHR_ prefix.
DB_ENGINE = env.str("DB_ENGINE", default="postgres")
if DB_ENGINE == "postgres":
    # Own schema "hr" in the shared info_hr database (playbook 3A: own schema next to the ERP).
    # Falls back to public only in throwaway test databases; info_hr.public is not writable by the app role.
    DATABASES = {"default": env.db("DATABASE_URL")}
    # Optional: same server and login, another database (used by scripts/demo.py for info_hr_demo).
    if env.str("DJANGO_DB_NAME", default=""):
        DATABASES["default"]["NAME"] = env.str("DJANGO_DB_NAME")
    DATABASES["default"]["OPTIONS"] = {"options": "-c search_path=hr,public"}
elif DB_ENGINE == "firebird":
    # Driver options, added only when set: the Firebird client library (default: the backend's Firebird 3
    # install path) and the SQL dialect (default 1, the dialect MACS uses).
    FIREBIRD_CLIENT_LIBRARY = env.str("FIREBIRD_CLIENT_LIBRARY", default="")
    FIREBIRD_DIALECT = env.str("FIREBIRD_DIALECT", default="")
    firebird_options = {"charset": "UTF8", "lock_timeout": 3}
    if FIREBIRD_CLIENT_LIBRARY:
        firebird_options["fb_client_library"] = FIREBIRD_CLIENT_LIBRARY
    if FIREBIRD_DIALECT:
        firebird_options["sql_dialect"] = env.int("FIREBIRD_DIALECT")
    DATABASES = {
        "default": {
            "ENGINE": "infohr_firebird",
            "HOST": env.str("FIREBIRD_HOST", default=""),
            "PORT": env.str("FIREBIRD_PORT", default=""),
            "NAME": env.str("FIREBIRD_NAME"),
            "USER": env.str("FIREBIRD_USER", default="SYSDBA"),
            "PASSWORD": env.str("FIREBIRD_PASSWORD", default=""),
            # Dialect 1 has no timezone type: with USE_TZ, times are read and written as local
            # wall-clock time in this zone, as MACS does (ruling R12). Required for Firebird.
            "TIME_ZONE": TIME_ZONE,
            "OPTIONS": firebird_options,
        }
    }
    # django.contrib.postgres is dropped and the backend app added: its system checks and fb_guard command come from it.
    INSTALLED_APPS = [app for app in INSTALLED_APPS if app != "django.contrib.postgres"] + ["infohr_firebird", "hr_sql"]
    # Governed SQL (app/hr_sql): the assistant's read-only queries run on this second alias, on the same file. Its login
    # is FIREBIRD_GOVERNED_USER with FIREBIRD_GOVERNED_PASSWORD when FIREBIRD_GOVERNED_USER is set (the read-only login
    # from scripts/grant_governed_fb.sql). When it is not set, the default login is used (development only). The
    # password is read only together with its user.
    _fb_default = DATABASES["default"]
    _governed_user = env.str("FIREBIRD_GOVERNED_USER", default="")
    DATABASES["governed"] = {
        **_fb_default,
        "USER": _governed_user or _fb_default["USER"],
        "PASSWORD": env.str("FIREBIRD_GOVERNED_PASSWORD", default="") if _governed_user else _fb_default["PASSWORD"],
        "OPTIONS": dict(_fb_default["OPTIONS"]),
    }
    # fields.E180 says the backend has no native JSON type. The backend stores JSON as text, which
    # round-trips (firebird3-foundation Task 4), so the check is silenced rather than lying in the feature flag.
    SILENCED_SYSTEM_CHECKS = ["fields.E180"]
    # models.W036 (no partial unique indexes) is emulated for the rules listed in emulated.py; E010 errors
    # for any other conditional unique constraint, so the silence cannot hide a missing rule.
    SILENCED_SYSTEM_CHECKS = [*SILENCED_SYSTEM_CHECKS, "models.W036"]
    # Firebird migration set (ruling R26): these eight apps use generated initial migrations (migrations_fb),
    # because the PostgreSQL history creates columns named with reserved words before renaming them. The
    # PostgreSQL history is never edited; macs and the contrib apps keep theirs.
    MIGRATION_MODULES = {
        "accounts": "accounts.migrations_fb",
        "lists": "lists.migrations_fb",
        "leave": "leave.migrations_fb",
        "recruitment": "recruitment.migrations_fb",
        "reports": "reports.migrations_fb",
        "employees": "employees.migrations_fb",
        "checklists": "checklists.migrations_fb",
        "assistant": "assistant.migrations_fb",
        "hr_mcp": "hr_mcp.migrations_fb",
    }
else:
    raise ImproperlyConfigured(f"DB_ENGINE must be 'postgres' or 'firebird', not {DB_ENGINE!r}.")

# Public welcome page with the demo-request form (app/welcome). Off by default; the app is loaded only when the flag is on.
PUBLIC_WELCOME = env.bool("PUBLIC_WELCOME", default=False)
if PUBLIC_WELCOME:
    INSTALLED_APPS = [*INSTALLED_APPS, "welcome"]

# Demo-request mail (app/welcome). Save-first: a request is stored even when mail fails or is not configured.
DEMO_REQUEST_NOTIFY = [a.strip() for a in env.list("DEMO_REQUEST_NOTIFY", default=[]) if a.strip()]  # who gets a mail per new demo request
EMAIL_HOST = env.str("EMAIL_HOST", default="")  # empty = mail not configured; the request is still saved
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env.str("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env.str("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=10)
DEFAULT_FROM_EMAIL = env.str("DEFAULT_FROM_EMAIL", default="MACS Human Capital <noreply@localhost>")
# Abuse limits for the public demo-request endpoint (app/welcome), per window of 3600 s. The per-IP limit applies only
# to publicly routable addresses; the store cap and the mail budget are global.
WELCOME_PER_IP_LIMIT = env.int("WELCOME_PER_IP_LIMIT", default=10)
WELCOME_MAIL_BUDGET = env.int("WELCOME_MAIL_BUDGET", default=30)  # mails per window; beyond it requests are stored, not mailed
WELCOME_STORE_CAP = env.int("WELCOME_STORE_CAP", default=300)  # stored requests per window; beyond it answer 429

# HR-owned table prefix in a shared database: IHR_ on Firebird (MACS already has HR_* tables), empty on PostgreSQL.
HR_TABLE_PREFIX = env.str("DJANGO_HR_TABLE_PREFIX", default="IHR_" if DB_ENGINE == "firebird" else "")
FB_GBAK = env.str("FB_GBAK", default=r"C:\Program Files\Firebird\Firebird_3_0\gbak.exe")  # cut-over backups (fb_cutover)
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
ORDER_FILES_ROOT = BASE_DIR / "private" / "orders"
ORDER_FILE_MAX_MB = 10
PRINT_JOBS_ROOT = BASE_DIR / "private" / "print_jobs"  # PDFs being built for «Сонгосныг хэвлэх» (app/private/ is gitignored)
PRINT_JOBS_INLINE = False  # tests set True: build the PDF in the request, not in a thread
RECRUITMENT_FILES_ROOT = BASE_DIR / "private" / "recruitment"  # candidate CVs (app/private/ is gitignored)
ORDER_TEMPLATES_DIR = BASE_DIR.parent / "order_templates"  # Word templates of the six order types
# Request header that carries the client IP behind a reverse proxy (e.g. "HTTP_X_FORWARDED_FOR").
# Empty = use REMOTE_ADDR. Used by the system log only. The proxy must APPEND the client's IP to this
# header, not trust a value the client supplied: the last comma-separated value is the one used.
AUDIT_TRUSTED_PROXY_HEADER = ""
# Fonts for the PDF of an order, first set whose four files all exist wins: (regular, bold, italic, bold italic).
# Times New Roman is the template font; the others are metric-compatible or fall-back Cyrillic fonts.
ORDER_PDF_FONT_SETS = [
    (
        "C:/Windows/Fonts/times.ttf",
        "C:/Windows/Fonts/timesbd.ttf",
        "C:/Windows/Fonts/timesi.ttf",
        "C:/Windows/Fonts/timesbi.ttf",
    ),
    tuple(
        f"/usr/share/fonts/truetype/liberation/LiberationSerif-{s}.ttf"
        for s in ("Regular", "Bold", "Italic", "BoldItalic")
    ),
    tuple(f"/usr/share/fonts/truetype/dejavu/DejaVuSerif{s}.ttf" for s in ("", "-Bold", "-Italic", "-BoldItalic")),
]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "login"
STATICFILES_DIRS = [BASE_DIR / "static"]
# Changed static files get a new URL (hash after collectstatic, ?v=mtime otherwise): config/storage.py
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "config.storage.VersionedStaticFilesStorage"},
}

# Failed-login counters (accounts/login_throttle.py). A file cache, so every worker on the server shares the
# counts and a restart keeps them; no database table is needed (the Firebird build has its own migrations).
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "throttle": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": env.str("DJANGO_THROTTLE_CACHE_DIR", default=str(BASE_DIR / "var" / "throttle")),
    },
}

# Everything the app loads is served by itself (static files are vendored), so no other site is allowed.
# Inline scripts and styles still exist in the templates, hence 'unsafe-inline' for those two until they move out.
# CSP_REPORT_ONLY=1 in .env makes the browser only report violations (to try a change without breaking pages).
CSP_REPORT_ONLY = env.bool("CSP_REPORT_ONLY", default=False)
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' 'unsafe-inline' 'unsafe-eval'",  # htmx hx-on/trigger filters and the admin's Alpine eval
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "font-src 'self' data:",
        "connect-src 'self'",
        "frame-src 'self' blob:",
        "worker-src 'self' blob:",
        "object-src 'self'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'self'",
    ]
)
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# The admin "+" opens its add form in an iframe modal (static/js/admin_related_modal.js).
# Other sites still cannot frame us.
X_FRAME_OPTIONS = "SAMEORIGIN"

# Admin theme (django-unfold). The admin is the back office for logins and roles;
# HR staff work in the app's own screens.
UNFOLD = {
    "SITE_TITLE": "MACS Human Capital",
    "SITE_HEADER": "MACS Human Capital",
    "SITE_SUBHEADER": _("Back office"),
    "SITE_SYMBOL": "badge",
    "SITE_URL": "/",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "SHOW_LANGUAGES": True,
    # Same red as the app's "violet" scale in static/css/input.css (UI_RULES §8).
    "COLORS": {
        "primary": {
            "50": "#fdf0ee",
            "100": "#fadbd8",
            "200": "#f5b7b1",
            "300": "#f1948a",
            "400": "#ec7063",
            "500": "#e74c3c",
            "600": "#c0392b",
            "700": "#a93226",
            "800": "#922b21",
            "900": "#7b241c",
            "950": "#4a1410",
        },
    },
    "STYLES": [lambda request: static("css/admin_polish.css")],  # tabs, checkbox grids, focus rings
    "SCRIPTS": [
        lambda request: static("js/admin_theme_sync.js"),  # one theme choice with the app (must load before Alpine)
        lambda request: static("js/admin_related_modal.js"),  # "+" opens a modal, not a window
        lambda request: static("js/admin_effective_perms.js"),  # role permissions shown ticked on the user page
        lambda request: static("js/admin_row_click.js"),  # whole list row opens the record
        lambda request: static("js/admin_tab_errors.js"),  # a form with errors opens the tab that holds the first one
        lambda request: static("js/money.js"),  # money boxes group digits by commas as typed (UI_RULES §2b)
        lambda request: static("js/select.js"),  # our dropdown on every admin select too (UI_RULES §2)
    ],
    "SIDEBAR": {
        "show_search": False,
        "show_all_applications": False,
        "navigation": [
            {
                "title": "Нүүр",
                "items": [
                    {"title": "Хяналтын самбар", "icon": "dashboard", "link": reverse_lazy("admin:index")},
                ],
            },
            {
                "title": _("Access"),
                "collapsible": True,
                "items": [
                    {"title": _("Users"), "icon": "person", "link": reverse_lazy("admin:accounts_user_changelist")},
                    {"title": _("Roles"), "icon": "shield_person", "link": reverse_lazy("admin:auth_group_changelist")},
                ],
            },
            {
                "title": "MCP хандалт",
                "collapsible": True,
                "items": [
                    {
                        "title": "MCP токенууд",
                        "icon": "key",
                        "link": reverse_lazy("admin:hr_mcp_mcptoken_changelist"),
                        "permission": lambda request: request.user.is_superuser,
                    },
                    {
                        "title": "MCP дуудлагын түүх",
                        "icon": "history",
                        "link": reverse_lazy("admin:hr_mcp_mcpcall_changelist"),
                        "permission": lambda request: request.user.is_superuser,
                    },
                ],
            },
            {
                "title": "Ажилтан",
                "collapsible": True,
                "items": [
                    {
                        "title": "Хэлтсүүд",
                        "icon": "apartment",
                        "link": reverse_lazy("admin:macs_department_changelist"),
                    },
                    {
                        "title": "Албан тушаалууд",
                        "icon": "work",
                        "link": reverse_lazy("admin:macs_position_changelist"),
                    },
                ],
            },
            {
                "title": "Тохиргоо",
                "collapsible": True,
                "items": [
                    {
                        "title": "Байгууллагын тохиргоо",
                        "icon": "settings",
                        "link": reverse_lazy("admin:employees_companysettings_changelist"),
                    },
                    {
                        "title": "Тушаалын загварууд",
                        "icon": "description",
                        "link": reverse_lazy("admin:employees_ordertemplate_changelist"),
                    },
                    {
                        "title": "Жагсаалтын загвар",
                        "icon": "checklist",
                        "link": reverse_lazy("admin:checklists_checklisttemplate_changelist"),
                    },
                ],
            },
            {
                "title": "Туслах",
                "collapsible": True,
                "items": [
                    {
                        "title": "Туслахын асуултууд",
                        "icon": "forum",
                        "link": reverse_lazy("admin:assistant_helpquestion_changelist"),
                    },
                    {
                        "title": "Сурсан жишээ, тест",
                        "icon": "school",
                        "link": reverse_lazy("admin:assistant_helpexample_changelist"),
                    },
                    {
                        "title": "Баталгаажуулсан асуултууд",  # needs native read
                        "icon": "verified",
                        "link": reverse_lazy("admin:assistant_verifiedquery_changelist"),
                        "permission": lambda request: request.user.has_perm("assistant.view_verifiedquery"),
                    },
                    {
                        "title": "Хадгалсан хүснэгтүүд",
                        "icon": "table_chart",
                        "link": reverse_lazy("admin:assistant_savedtable_changelist"),
                        "permission": lambda request: request.user.has_perm("assistant.view_savedtable"),
                    },
                    {
                        "title": "Туслахын тохиргоо",
                        "icon": "tune",
                        "link": reverse_lazy("admin:assistant_assistantsettings_changelist"),
                        "permission": lambda request: request.user.has_perm("assistant.change_assistantsettings"),
                    },
                ],
            },
        ],
    },
}

# Demo requests from the public welcome page (app/welcome). Shown only when that app is installed.
if PUBLIC_WELCOME:
    cast(dict[str, Any], UNFOLD["SIDEBAR"])["navigation"].append(
        {
            "title": "Нийтийн хуудас",
            "collapsible": True,
            "items": [
                {
                    "title": "Демо хүсэлтүүд",
                    "icon": "contact_mail",
                    "link": reverse_lazy("admin:welcome_demorequest_changelist"),
                    "permission": lambda request: request.user.has_perm("welcome.view_demorequest"),
                },
            ],
        },
    )
