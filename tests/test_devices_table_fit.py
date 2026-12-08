"""The Devices table hides its Model column when the table doesn't fit its box (issue #224).

There is no JS test harness, so these read the sidebar's index.html and check the pieces are
still wired up: the CSS rule, the fit function, and the calls from renderDevices and resize.
"""

from __future__ import annotations

import re
from pathlib import Path

INDEX = Path(__file__).parent.parent / "z2m_tracker" / "app" / "www" / "index.html"
HTML = INDEX.read_text(encoding="utf-8")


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
    assert 'classList.remove("fit-model")' in fn
    assert "scrollWidth > wrap.clientWidth + 1" in fn
    assert 'classList.add("fit-model")' in fn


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
