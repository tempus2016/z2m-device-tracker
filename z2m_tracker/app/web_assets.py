"""What the web server sends that is not JSON: the page with its CSP nonce, scripts, styles and language files.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import standalone
from main import HA_URL, I18N_DIR, LANG_RE, STANDALONE, VERSION, WWW


def _machine_count(code: str) -> int:
    """How many of the language's sidebar strings were filled by machine and wait for a check.

    The records in i18n/machine/ are written by scripts/i18n_fill.py. They are never served
    and never listed as languages: only this count reaches the browser.
    """
    try:
        keys = json.loads((I18N_DIR / "machine" / f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    return len(keys) if isinstance(keys, list) else 0


def i18n_file(name: str) -> bytes | None:
    """Sidebar translation file www/i18n/<name>.json; "index" lists the available languages."""
    if name == "index":
        languages = []
        for path in sorted(I18N_DIR.glob("*.json")):
            if not LANG_RE.match(path.stem):
                continue
            try:
                label = json.loads(path.read_text(encoding="utf-8")).get("language.name") or path.stem
            except (OSError, ValueError, AttributeError):
                continue
            languages.append({"code": path.stem, "name": label, "machine": _machine_count(path.stem)})
        return json.dumps({"languages": languages}).encode("utf-8")
    # Looked up among the files that exist, so the requested name never becomes a file path.
    files = {path.stem: path for path in I18N_DIR.glob("*.json") if LANG_RE.match(path.stem)}
    path = files.get(name)
    return path.read_bytes() if path else None


# --------------------------------------------------------------------- HTTP


def _frame_ancestors() -> str:
    """Who may show the page in a frame: Home Assistant's own origin. In plain Docker that is HA_URL,
    so the UI can sit in a Webpage dashboard; under Supervisor the ingress frame is this origin."""
    if STANDALONE and HA_URL:
        parts = urlsplit(HA_URL)
        return f"'self' {parts.scheme}://{parts.netloc}"
    return "'self'"


def page_csp(nonce: str) -> str:
    """Content-Security-Policy for the sidebar: only its own scripts (by this response's nonce) and this origin.

    The page runs on Home Assistant's origin inside the ingress frame, so a script injected through
    device data could reach the HA login. The policy stops any script but the page's own from running.
    """
    return "; ".join(
        (
            "default-src 'self'",
            f"script-src 'nonce-{nonce}'",
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data:",
            "font-src 'self'",
            "connect-src 'self'",
            "object-src 'none'",
            "base-uri 'none'",
            "form-action 'none'",
            f"frame-ancestors {_frame_ancestors()}",
        )
    )


# Standalone mode: the web UI's own sign-in, since no Supervisor checks the HA login first.
UI_PASSWORD = os.environ.get("UI_PASSWORD") or ""
sessions = standalone.Sessions()
login_throttle = standalone.LoginThrottle()
TRUSTED_PROXIES = standalone.trusted_proxies(os.environ.get("TRUSTED_PROXIES"))
# The sign-in page has no script at all; its form may only post back to this app.
LOGIN_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
    f"frame-ancestors {_frame_ancestors()}; base-uri 'none'"
)
# The page a browser lands on: the UI itself, or the sign-in page.
UI_PAGES = ("/", "/index.html")
GZIP_HEADERS = {"Content-Encoding": "gzip", "Vary": "Accept-Encoding"}
# The sidebar's stylesheet and scripts (index.html loads some, js/lazy.js the rest on demand), served from this fixed list so a
# request path never becomes a file path.
ASSETS = {
    "/app.css": (WWW / "app.css", "text/css; charset=utf-8"),
    **{f"/js/{f.name}": (f, "text/javascript; charset=utf-8") for f in sorted((WWW / "js").glob("*.js"))},
}
_files: dict[Path, tuple[int, bytes, bytes]] = {}


def www_bytes(path: Path) -> tuple[bytes, bytes]:
    """A file from www/ plain and gzipped, read again only when the file changed."""
    stamp = path.stat().st_mtime_ns
    cached = _files.get(path)
    if cached is None or cached[0] != stamp:
        raw = path.read_bytes()
        cached = _files[path] = (stamp, raw, gzip.compress(raw, compresslevel=6))
    return cached[1], cached[2]


def i18n_bytes(name: str) -> tuple[bytes, bytes] | None:
    """A sidebar translation file (see i18n_file) plain and gzipped. The language files are the
    biggest download of a first page load, so their gzipped copy is kept like an asset's."""
    if name == "index":
        raw = i18n_file(name)
        return raw, gzip.compress(raw, compresslevel=6)
    # Looked up among the files that exist, so the requested name never becomes a file path.
    files = {path.stem: path for path in I18N_DIR.glob("*.json") if LANG_RE.match(path.stem)}
    path = files.get(name)
    try:
        return www_bytes(path) if path else None
    except OSError:
        return None


def page_with_nonce(nonce: str) -> bytes:
    """index.html with this response's CSP nonce on each of its <script> tags.

    The app version goes on <body>, so the page knows it before any request is answered (offline.js
    only shows a stored snapshot made by the same version).
    """
    raw, _ = www_bytes(WWW / "index.html")
    return raw.replace(b"<script ", f'<script nonce="{nonce}" '.encode()).replace(
        b"<body>", f'<body data-app="{VERSION}">'.encode(), 1
    )
