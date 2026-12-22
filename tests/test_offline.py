"""The snapshot the sidebar keeps in the browser: when it may be shown, kept or must go.

The decisions live in www/js/offline.js as plain functions with no page behind them, so node can load
the file and run them. Those tests are skipped where node is not installed.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "z2m_tracker" / "app" / "www"
OFFLINE = WWW / "js" / "offline.js"
CORE = (WWW / "js" / "core.js").read_text(encoding="utf-8")
BOOT = (WWW / "js" / "boot.js").read_text(encoding="utf-8")
PAGE = (WWW / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")

NOW = 1_800_000_000_000
HOUR = 3_600_000
DAY = 24 * HOUR
SNAPSHOT = json.dumps({"devices": [{"ieee": "0xf00dcafe00000001", "friendly_name": "Sim Motion Hall"}]})

needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def run(expr: str, *args):
    """The value of a JS expression; `o` is offline.js and `a` the list of arguments."""
    script = f"const o = require(process.argv[1]); const a = JSON.parse(process.argv[2]); console.log(JSON.stringify({expr}));"
    done = subprocess.run(
        [NODE, "-e", script, str(OFFLINE), json.dumps(list(args))],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    return json.loads(done.stdout)


def usable(stored, now=NOW, version="9.9.9"):
    return run("o.offlineUsable(a[0], a[1], a[2])", stored, now, version)


def stored(age=HOUR, version="9.9.9", text=SNAPSHOT):
    return {"at": NOW - age, "version": version, "json": text}


@needs_node
def test_a_fresh_copy_from_this_version_is_shown():
    assert usable(stored()) is True
    assert usable(stored(age=0)) is True
    assert usable(stored(age=7 * DAY - 1)) is True


@needs_node
def test_a_copy_seven_days_old_is_not_shown():
    assert usable(stored(age=7 * DAY)) is False
    assert usable(stored(age=30 * DAY)) is False


@needs_node
def test_a_copy_from_another_version_is_not_shown():
    assert usable(stored(version="9.9.8")) is False
    # A page that doesn't know its own version shows nothing, even if the copy has none either.
    assert usable(stored(version=""), version="") is False
    assert usable(stored(), version=None) is False


@needs_node
def test_a_copy_stamped_in_the_future_is_not_shown():
    # A clock set back a few minutes is fine; a day ahead is not.
    assert usable(stored(age=-60_000)) is True
    assert usable(stored(age=-DAY)) is False


@needs_node
def test_nothing_or_rubbish_is_not_shown():
    for bad in (None, "text", 5, [], {}, {"at": NOW, "version": "9.9.9"}, stored(text="")):
        assert usable(bad) is False, bad
    assert usable({"at": "yesterday", "version": "9.9.9", "json": SNAPSHOT}) is False
    assert usable({"at": None, "version": "9.9.9", "json": SNAPSHOT}) is False


@needs_node
def test_size_cap():
    cap = run("o.OFFLINE_MAX_CHARS")
    assert cap == 8_000_000
    assert run("o.offlineFits(a[0])", SNAPSHOT) is True
    assert run("o.offlineFits('x'.repeat(a[0]))", cap) is True
    assert run("o.offlineFits('x'.repeat(a[0]))", cap + 1) is False
    assert run("o.offlineFits(a[0])", "") is False
    assert run("o.offlineFits(a[0])", None) is False


@needs_node
def test_demo_data_is_never_kept():
    assert run("o.offlineDemo(a[0])", {"devices": []}) is False
    assert run("o.offlineDemo(a[0])", {"devices": [], "options": {}}) is False
    assert run("o.offlineDemo(a[0])", {"demo": True}) is True
    assert run("o.offlineDemo(a[0])", {"demo": 24, "devices": []}) is True
    assert run("o.offlineDemo(a[0])", {"demo": 0, "devices": []}) is False
    assert run("o.offlineDemo(a[0])", None) is False


@needs_node
def test_a_copy_that_is_not_a_snapshot_is_dropped():
    assert run("o.offlineParse(a[0])", stored())["devices"][0]["friendly_name"] == "Sim Motion Hall"
    assert run("o.offlineParse(a[0])", stored(text="{not json")) is None
    assert run("o.offlineParse(a[0])", stored(text='{"devices": 3}')) is None
    assert run("o.offlineParse(a[0])", stored(text="null")) is None


@needs_node
def test_saves_are_spaced_out_unless_something_changed():
    assert run("o.offlineSaveDue(a[0], a[1], false)", 0, NOW) is True
    assert run("o.offlineSaveDue(a[0], a[1], false)", NOW - 5000, NOW) is False
    assert run("o.offlineSaveDue(a[0], a[1], false)", NOW - 30000, NOW) is True
    assert run("o.offlineSaveDue(a[0], a[1], true)", NOW - 5000, NOW) is True


@needs_node
def test_banner_names_the_stored_copy_or_the_last_live_data():
    at = "o.offlineBannerAt(a[0], a[1])"
    # A stored copy on screen: its time, whatever else is going on.
    assert run(at, {"stale": NOW - HOUR}, NOW) == NOW - HOUR
    # Live and answering: no banner.
    assert run(at, {"loadedAt": NOW - 4000, "down": None}, NOW) is None
    # Failing for 10 s: the plain "can't reach" banner still. Past 20 s: the time of the last live data.
    assert run(at, {"loadedAt": NOW - 60000, "down": NOW - 10000}, NOW) is None
    assert run(at, {"loadedAt": NOW - 60000, "down": NOW - 20000}, NOW) is None
    assert run(at, {"loadedAt": NOW - 60000, "down": NOW - 21000}, NOW) == NOW - 60000
    # Never had live data, or the page failed to draw: the error stays.
    assert run(at, {"down": NOW - 60000}, NOW) is None
    assert run(at, {"loadedAt": NOW - 60000, "down": NOW - 60000, "broken": True}, NOW) is None


@needs_node
def test_deleting_data_removes_the_copy():
    forgets = "o.offlineForgets(a[0])"
    for path in ("api/forget", "api/forget_removed", "api/restore"):
        assert run(forgets, path) is True, path
    for path in ("api/forget_undo", "api/note", "api/devices", "api/restore_settings", ""):
        assert run(forgets, path) is False, path


def test_page_loads_the_script_before_the_ones_that_use_it():
    assert PAGE.index('"js/core.js"') < PAGE.index('"js/offline.js"') < PAGE.index('"js/boot.js"')


def test_changes_are_refused_while_a_stored_copy_shows():
    # One place sends every change: it must refuse before it reaches fetch.
    helper = CORE[CORE.index("const api = async (path, body) => {") : CORE.index("const state = {")]
    assert CORE.count("fetch(") == 3  # api(), the page data (a read, fetchAll) and the language files
    block = helper.index("if (body !== undefined && state.stale)")
    assert block < helper.index("fetch(path, opts)")
    assert 't("offline.blocked")' in helper[block : helper.index("fetch(path, opts)")]
    assert "offlineTouched(path)" in helper


def test_live_data_clears_the_stored_copy_flag_and_reuses_the_connection_banner():
    load = CORE[CORE.index("const load = async") : CORE.index("const poll = async")]
    assert "state.stale = null;" in load
    assert "offlineKeep(data)" in load
    # One banner element, driven by setLive: no second one in the page.
    assert PAGE.count('id="conn"') == 1
    assert "connBanner(ok, err);" in CORE
    assert "offlineBannerAt(state, Date.now())" in CORE
    assert BOOT.index("offlineShow();") < BOOT.index("await load();\n    sinceCheck();")


def test_no_service_worker():
    for script in (WWW / "js").glob("*.js"):
        assert "serviceWorker" not in script.read_text(encoding="utf-8"), script.name


def test_strings_exist():
    en = json.loads((WWW / "i18n" / "en.json").read_text(encoding="utf-8"))
    for key in ("offline.title", "offline.waiting", "offline.lost", "offline.blocked"):
        assert en.get(key), key
    assert "{time}" in en["offline.title"]


def test_page_carries_the_app_version():
    import main
    import web_assets

    page = web_assets.page_with_nonce("abc123").decode()
    assert f'<body data-app="{main.VERSION}">' in page
    assert page.count("data-app=") == 1
    assert '<script nonce="abc123" src="js/offline.js">' in page
