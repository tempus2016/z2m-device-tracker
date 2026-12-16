"""The sidebar is index.html plus app.css and the classic scripts in www/js/, with no build step.

The scripts share one global scope and run in the order index.html lists them, and the app serves
them from a fixed list with a CSP nonce on each tag. These check the pieces stay in step.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "z2m_tracker" / "app" / "www"
PAGE = (WWW / "index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "z2m_tracker" / "app" / "main.py").read_text(encoding="utf-8")
SCRIPTS = re.findall(r'<script src="(js/[a-z]+\.js)"></script>', PAGE)


def test_page_loads_every_script_once_and_nothing_else():
    on_disk = sorted(f"js/{f.name}" for f in (WWW / "js").glob("*.js"))
    assert SCRIPTS, "index.html loads no scripts"
    assert sorted(SCRIPTS) == on_disk
    assert len(set(SCRIPTS)) == len(SCRIPTS)
    # Every <script> tag is one of those, so the server's nonce reaches each of them. Tags are matched in
    # any case: the server only adds the nonce to a lower-case "<script ", so an upper-case tag must fail here.
    assert len(re.findall(r"<script\b", PAGE, re.IGNORECASE)) == len(SCRIPTS)
    assert all(tag.startswith("<script ") for tag in re.findall(r"<script\b[^>]*>", PAGE, re.IGNORECASE))


def test_page_links_the_stylesheet_relatively():
    # Ingress serves the page under a path prefix: a leading slash would miss it.
    assert '<link rel="stylesheet" href="app.css" />' in PAGE
    assert "<style" not in PAGE
    assert 'src="/' not in PAGE and 'href="/' not in PAGE


def test_each_script_is_strict():
    for src in SCRIPTS:
        lines = (WWW / src).read_text(encoding="utf-8").split("\n")
        assert '"use strict";' in lines[:3], src


def test_scripts_share_no_top_level_name_twice():
    # Top-level const/let in classic scripts share one scope: a repeated name stops the later file.
    seen: dict[str, str] = {}
    for src in SCRIPTS:
        for name in re.findall(r"^  (?:const|let) ([A-Za-z_$][\w$]*)\b", (WWW / src).read_text(encoding="utf-8"), re.M):
            assert name not in seen, f"{name} in {src} and {seen[name]}"
            seen[name] = src


def test_server_serves_the_stylesheet_and_scripts():
    assert '"/app.css": (WWW / "app.css", "text/css; charset=utf-8")' in MAIN
    assert 'f"/js/{f.name}": (f, "text/javascript; charset=utf-8")' in MAIN
    assert '(WWW / "js").glob("*.js")' in MAIN
    assert "elif path in ASSETS:" in MAIN


def test_page_csp_allows_only_the_nonce():
    # One script-src in the app: the page's, which names this response's nonce and nothing else.
    assert MAIN.count("script-src") == 1
    assert "f\"script-src 'nonce-{nonce}'\"" in MAIN
    assert 'raw.replace(b"<script ", f\'<script nonce="{nonce}" \'.encode())' in MAIN


def test_every_icon_the_scripts_name_is_in_the_icon_set():
    # An icon missing from MDI silently falls back to a question mark.
    import json

    core = (WWW / "js" / "core.js").read_text(encoding="utf-8")
    icons = json.loads(re.search(r"const MDI = (\{.*?\});", core, re.S).group(1))
    named = set(re.findall(r'data-i="([a-z0-9-]+)"', PAGE))
    for script in (WWW / "js").glob("*.js"):
        text = script.read_text(encoding="utf-8")
        named |= set(re.findall(r'\bic\("([a-z0-9-]+)"', text))
        named |= set(re.findall(r'\b(?:i|icon): "([a-z0-9-]+)"', text))
        named |= set(re.findall(r'\bsubEmpty\("([a-z0-9-]+)"', text))
        named |= set(re.findall(r'SEL_ACTIONS\.push\(\["[^"]+", "[^"]+", "([a-z0-9-]+)"', text))
        for pair in re.findall(r'\bic\(\w+ \? "([a-z0-9-]+)" : "([a-z0-9-]+)"', text):
            named |= set(pair)
    kinds = re.search(r"const KIND_ICON = \{(.*?)\};", core, re.S).group(1)
    named |= set(re.findall(r':\s*"([a-z0-9-]+)"', kinds))
    assert sorted(named - icons.keys()) == []
