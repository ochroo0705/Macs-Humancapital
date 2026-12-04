"""Content-Security-Policy for the SPA and for the gateway's own static pages.

The SPA's ``index.html`` carries one pre-paint inline script. Rather than allow ``'unsafe-inline'``
for scripts, each inline script's sha256 is listed in ``script-src``. The hashes are computed from the
exact text between the tags, so any edit to that script changes the policy with the build.
"""

from __future__ import annotations

import base64
import hashlib
import re

# An HTML comment (matched and skipped, so a commented-out script is not hashed) or a
# <script ...>body</script> (attribute part is group 1, body is group 2). Matched left to right,
# so a script inside a comment is consumed by the comment alternative first.
_TOKEN_RE = re.compile(r"<!--.*?-->|<script(\s[^>]*)?>(.*?)</script\s*>", re.IGNORECASE | re.DOTALL)
_SRC_ATTR_RE = re.compile(r"(?:^|\s)src\s*=", re.IGNORECASE)
_TYPE_ATTR_RE = re.compile(r"(?:^|\s)type\s*=\s*[\"']?([^\"'\s>]*)", re.IGNORECASE)

# The gateway's own pages (not-found, offline, update pending) have no scripts at all.
PAGE_CSP = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"

# style-src allows 'unsafe-inline' because React and Tailwind set inline style attributes. This is a
# known loosening: styles can be injected, but scripts cannot (script-src has no 'unsafe-inline').
# blob: is needed for the order-template PDF preview: an <iframe> whose src is a blob: URL (PreviewPanel.tsx).
# The app uses no <object> or <embed>, so object-src stays 'none'. Chrome's built-in PDF viewer is an
# embed inside that iframe; that is not browser-tested yet (see the report).
_FIXED_DIRECTIVES = (
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "connect-src 'self' blob:",
    "frame-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'self'",
    "frame-ancestors 'none'",
    "form-action 'self'",
)


def _inline_script_bodies(html: str) -> list[str]:
    """Bodies of the inline classic scripts, in document order.

    Skipped: scripts inside HTML comments, scripts with a src attribute, and JSON data blocks.
    A quoted '>' inside a script's attributes ends the tag early and so hashes the wrong text; that
    fails closed (the real script is blocked) and never widens the policy.
    """
    bodies: list[str] = []
    for match in _TOKEN_RE.finditer(html):
        if match.group(0).startswith("<!--"):
            continue
        attrs = match.group(1) or ""
        if _SRC_ATTR_RE.search(attrs):
            continue
        type_match = _TYPE_ATTR_RE.search(attrs)
        if type_match and "json" in type_match.group(1).lower():
            continue
        bodies.append(match.group(2))
    return bodies


def _sha256_source(text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return "'sha256-" + base64.b64encode(digest).decode("ascii") + "'"


def csp_for(index_html: str) -> str:
    """The SPA policy for a build whose index.html is ``index_html``: one hash per inline script, no unsafe-inline."""
    sources: list[str] = ["'self'"]
    for body in _inline_script_bodies(index_html):
        source = _sha256_source(body)
        if source not in sources:
            sources.append(source)
    directives = ["default-src 'self'", "script-src " + " ".join(sources), *_FIXED_DIRECTIVES]
    return "; ".join(directives)
