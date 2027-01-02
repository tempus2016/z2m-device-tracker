"""The sidebar is index.html plus app.css and the classic scripts in www/js/, with no build step.

The scripts share one global scope. index.html lists the ones the first screen needs, in the order they
run; js/lazy.js adds the rest on demand, part by part. The app serves them all from a fixed list, with a
CSP nonce on each tag of the page. These check the pieces stay in step.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "z2m_tracker" / "app" / "www"
PAGE = (WWW / "index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "z2m_tracker" / "app" / "main.py").read_text(encoding="utf-8")
# The web server lives in two modules: the page, its CSP and ASSETS, then the request handler.
WEB = "".join(
    (ROOT / "z2m_tracker" / "app" / name).read_text(encoding="utf-8") for name in ("web_assets.py", "web_server.py")
)
SCRIPTS = re.findall(r'<script src="(js/[a-z]+\.js)"></script>', PAGE)
LAZY_JS = (WWW / "js" / "lazy.js").read_text(encoding="utf-8")
# The parts lazy.js loads on demand: {"network": ["js/coverage.js", ...], ...}.
PARTS = {
    part: [f"js/{name}.js" for name in re.findall(r'"([a-z]+)"', files)]
    for part, files in re.findall(
        r"^    ([a-z]+): \[([^\]]*)\],$",
        re.search(r"^  const PARTS = \{\n(.*?)^  \};", LAZY_JS, re.M | re.S).group(1),
        re.M,
    )
}
ON_DEMAND = [src for files in PARTS.values() for src in files]
EVERY = SCRIPTS + ON_DEMAND


def test_every_script_is_loaded_at_the_start_or_on_demand_and_never_both():
    on_disk = sorted(f"js/{f.name}" for f in (WWW / "js").glob("*.js"))
    assert SCRIPTS, "index.html loads no scripts"
    assert ON_DEMAND, "lazy.js names no scripts"
    # Every file under js/ is in exactly one of the two lists, and in one part only: a script that
    # ran twice would stop on its first top-level const.
    assert sorted(EVERY) == on_disk
    assert len(set(EVERY)) == len(EVERY)
    assert not set(SCRIPTS) & set(ON_DEMAND)


def test_page_loads_only_the_scripts_of_the_first_screen():
    # Every <script> tag is one of those, so the server's nonce reaches each of them. Tags are matched in
    # any case: the server only adds the nonce to a lower-case "<script ", so an upper-case tag must fail here.
    assert len(re.findall(r"<script\b", PAGE, re.IGNORECASE)) == len(SCRIPTS)
    assert all(tag.startswith("<script ") for tag in re.findall(r"<script\b[^>]*>", PAGE, re.IGNORECASE))


def test_page_links_the_stylesheet_relatively():
    # Ingress serves the page under a path prefix: a leading slash would miss it.
    assert '<link rel="stylesheet" href="app.css" />' in PAGE
    assert "<style" not in PAGE
    assert 'src="/' not in PAGE and 'href="/' not in PAGE


def test_the_loader_comes_first_and_boot_last():
    # lazy.js needs core.js and nothing else; every later script may call need() and partReady().
    assert SCRIPTS[:2] == ["js/core.js", "js/lazy.js"]
    assert SCRIPTS[-1] == "js/boot.js"
    assert "js/actions.js" in SCRIPTS


def test_views_and_actions_name_parts_that_exist():
    for table in ("VIEW_PART", "ACT_PART"):
        body = re.search(rf"^  const {table} = \{{(.*?)\}};$", LAZY_JS, re.M).group(1)
        named = re.findall(r': "([a-z]+)"', body)
        assert named and set(named) <= set(PARTS), table
    # A part's scripts load in the order the page used to list them.
    assert PARTS["network"] == [
        "js/coverage.js",
        "js/network.js",
        "js/map.js",
        "js/playback.js",
        "js/marks.js",
        "js/btcoverage.js",
        "js/groups.js",
        "js/zlog.js",
        "js/zsetup.js",
    ]
    assert PARTS["settings"] == ["js/rules.js", "js/settings.js"]


def test_a_script_added_on_demand_carries_the_page_nonce():
    # The policy stays nonce-only: the loader copies this response's nonce on to each script it adds.
    assert "nonce: document.currentScript?.nonce" in LAZY_JS
    assert "s.nonce = LAZY.nonce" in LAZY_JS
    assert "strict-dynamic" not in WEB and "unsafe-eval" not in WEB
    assert LAZY_JS.count('document.createElement("script")') == 1
    for src in EVERY:
        if src != "js/lazy.js":
            assert 'createElement("script")' not in (WWW / src).read_text(encoding="utf-8"), src


def test_each_script_is_strict():
    for src in EVERY:
        lines = (WWW / src).read_text(encoding="utf-8").split("\n")
        assert '"use strict";' in lines[:3], src


def test_scripts_share_no_top_level_name_twice():
    # Top-level const/let in classic scripts share one scope: a repeated name stops the later file.
    seen: dict[str, str] = {}
    for src in EVERY:
        for name in re.findall(r"^  (?:const|let) ([A-Za-z_$][\w$]*)\b", (WWW / src).read_text(encoding="utf-8"), re.M):
            assert name not in seen, f"{name} in {src} and {seen[name]}"
            seen[name] = src


def test_server_serves_the_stylesheet_and_scripts():
    assert '"/app.css": (WWW / "app.css", "text/css; charset=utf-8")' in WEB
    assert 'f"/js/{f.name}": (f, "text/javascript; charset=utf-8")' in WEB
    assert '(WWW / "js").glob("*.js")' in WEB
    assert "elif path in ASSETS:" in WEB


def test_page_csp_allows_only_the_nonce():
    # One script-src in the app: the page's, which names this response's nonce and nothing else.
    assert WEB.count("script-src") == 1
    assert "f\"script-src 'nonce-{nonce}'\"" in WEB
    assert 'raw.replace(b"<script ", f\'<script nonce="{nonce}" \'.encode())' in WEB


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
