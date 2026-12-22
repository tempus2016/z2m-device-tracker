"""The Devices table hides its Model column when the table doesn't fit its box (issue #224).

There is no JS test harness, so these read the sidebar's source (index.html, app.css and the
js/ files it loads) and check the pieces are still wired up: the CSS rule, the fit function, and the calls from renderDevices and resize.
"""

from __future__ import annotations

import re
from pathlib import Path

WWW = Path(__file__).parent.parent / "z2m_tracker" / "app" / "www"
_PAGE = (WWW / "index.html").read_text(encoding="utf-8")
# Every script: index.html lists some, js/lazy.js loads the others on demand.
_SCRIPTS = sorted(f"js/{f.name}" for f in (WWW / "js").glob("*.js"))
HTML = "\n".join(
    [_PAGE, (WWW / "app.css").read_text(encoding="utf-8")]
    + [(WWW / src).read_text(encoding="utf-8") for src in _SCRIPTS]
)


def _block(start: str, end: str) -> str:
    i = HTML.index(start)
    return HTML[i : HTML.index(end, i)]


def test_fit_model_css_hides_model_column():
    assert re.search(
        r"table\.dt\.fit-model th\.col-model,\s*table\.dt\.fit-model td\.col-model\s*\{\s*display:\s*none;?\s*\}", HTML
    )


def test_width_media_rule_kept():
    assert "@media (max-width: 1360px)" in HTML
    assert "table.dt th.col-model, table.dt td.col-model { display: none; }" in HTML


def test_fit_function_measures_devices_table_only():
    fn = _block("const fitDevTable = ", "};")
    assert "#view .split-list .table-wrap > table.dt" in fn
    assert re.search(r'classList\.remove\("fit-model",\s*"fit-wrap",\s*"fit-seen",\s*"fit-tight"\)', fn)
    assert "scrollWidth > wrap.clientWidth + 1" in fn
    assert 'classList.add("fit-model")' in fn


def test_fit_function_steps_in_order_behind_overflow_checks():
    fn = _block("const fitDevTable = ", "};")
    remove = fn.index("classList.remove(")
    steps = [fn.index(f'classList.add("{c}")') for c in ("fit-model", "fit-wrap", "fit-seen", "fit-tight")]
    assert remove < steps[0] < steps[1] < steps[2] < steps[3]
    for c in ("fit-model", "fit-wrap", "fit-seen", "fit-tight"):
        line = next(ln for ln in fn.splitlines() if f'classList.add("{c}")' in ln)
        assert "overflows()" in line or "scrollWidth > wrap.clientWidth + 1" in line


def test_fit_wrap_css_lets_status_wrap():
    m = re.search(r"table\.dt\.fit-wrap th\.col-status,\s*table\.dt\.fit-wrap td\.col-status\s*\{([^}]*)\}", HTML)
    assert m
    assert "white-space: normal" in m.group(1)
    assert "min-width" in m.group(1)
    assert re.search(r"table\.dt\.fit-wrap th\s*\{[^}]*white-space:\s*normal", HTML)


def test_fit_seen_css_hides_last_seen_and_shows_it_under_status():
    assert re.search(
        r"table\.dt\.fit-seen th\.col-seen,\s*table\.dt\.fit-seen td\.col-seen\s*\{\s*display:\s*none;?\s*\}", HTML
    )
    assert re.search(r"table\.dt\.fit-seen \.st-seen\s*\{[^}]*display:\s*block", HTML)
    assert re.search(r"table\.dt\.fit-seen \.st-seen::before\s*\{\s*content:\s*none", HTML)


def test_status_and_last_seen_cells_carry_classes():
    assert 'col("status", "devices.col.status", "col-status")' in HTML
    assert 'col("last_seen", "devices.col.last_seen", "hide-md col-seen")' in HTML
    assert '<td class="hide-sm col-status"><span class="st"' in HTML
    assert '<td class="cell-sub hide-md col-seen" title="${seenTitle}">${seen}</td>' in HTML


def test_tablet_seen_rule_kept():
    assert (
        "@media (min-width: 601px) and (max-width: 870px) { .dt .st-seen { display: block; padding-left: 16px;"
        " font-size: 12px; } .dt .st-seen::before { content: none; } }"
    ) in HTML


def test_render_devices_calls_fit_on_both_paths():
    body = _block("const renderDevices = (", "const restoreBindingsBtn")
    list_only = body[body.index("if (listOnly &&") : body.index("return;", body.index("if (listOnly &&"))]
    assert "fitDevTable()" in list_only
    full = body[body.index("view.innerHTML = html;") :]
    assert "fitDevTable()" in full


def test_resize_refits_devices_table():
    handler = _block('window.addEventListener("resize", () => {\n    clearTimeout(window._rz);', "});")
    assert 'state.view === "devices"' in handler
    assert "fitDevTable()" in handler


def test_fit_tight_drops_the_minimum_width_and_narrows_cells():
    assert re.search(r"table\.dt\.fit-tight\s*\{\s*min-width:\s*0;?\s*\}", HTML)
    assert re.search(
        r"table\.dt\.fit-tight th,\s*table\.dt\.fit-tight td\s*\{[^}]*padding-left:\s*8px;\s*padding-right:\s*8px", HTML
    )
    assert re.search(r"table\.dt\.fit-tight \.name,\s*table\.dt\.fit-tight \.name-2\s*\{\s*max-width:\s*220px", HTML)
