# Page copy is a first draft written for a native Mongolian reader. Ask a native
# speaker to review the wording before these pages are shown to tenants.
"""Static pages the gateway serves when it cannot hand over the tenant's app.

Each page is complete HTML with inline CSS only and no external assets, so it
renders even when the tenant's own server is unreachable.
"""

from __future__ import annotations

# frps answers 404 for an offline or unknown tenant. deploy/frp/offline-404.html (frps custom404Page)
# carries this marker, so the gateway can tell that 404 from a real 404 of the tenant's own app.
OFFLINE_MARKER = b"<!-- hc-frps-offline -->"

_STYLE = """
:root { color-scheme: light dark; --bg: #f5f6f8; --fg: #1d2330; --muted: #5b6474; }
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) { --bg: #14171d; --fg: #e8ebf1; --muted: #9aa3b2; }
}
:root[data-theme="dark"] { --bg: #14171d; --fg: #e8ebf1; --muted: #9aa3b2; }
html, body { margin: 0; padding: 0; }
body {
  background: var(--bg);
  color: var(--fg);
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
}
main { max-width: 32rem; padding: 2rem 1rem; text-align: center; }
h1 { font-size: 1.5rem; margin: 0 0 0.75rem; }
p { font-size: 1rem; line-height: 1.5; color: var(--muted); margin: 0; }
"""


def _page(heading: str, body: str) -> bytes:
    html = (
        "<!doctype html>\n"
        '<html lang="mn">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>MACS Human Capital</title>\n"
        f"<style>{_STYLE}</style>\n"
        "</head>\n"
        "<body>\n"
        "<main>\n"
        f"<h1>{heading}</h1>\n"
        f"<p>{body}</p>\n"
        "</main>\n"
        "</body>\n"
        "</html>\n"
    )
    return html.encode("utf-8")


def not_found_page() -> bytes:
    """Shown when the address does not match any company, or the company is switched off."""
    return _page(
        "Хаяг олдсонгүй",
        "Энэ компанийн хаяг олдсонгүй эсвэл идэвхгүй болсон байна.",
    )


def offline_page() -> bytes:
    """Shown when the company's server cannot be reached."""
    return _page(
        "Компанийн сервер холбогдсонгүй",
        "Түр хүлээгээд дахин оролдоно уу.",
    )


def update_pending_page() -> bytes:
    """Shown while the company's system is being updated to a new version."""
    return _page(
        "Шинэчлэлт хүлээгдэж байна",
        "Энэ компанийн систем шинэчлэгдэж байна. Шинэ хувилбар удахгүй бэлэн болно.",
    )
