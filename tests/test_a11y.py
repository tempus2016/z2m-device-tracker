"""Accessibility checks that need no browser: colour contrast of the theme tokens, and names on controls."""

import re
from pathlib import Path

import pytest

WWW = Path(__file__).resolve().parents[1] / "z2m_tracker" / "app" / "www"
CSS = (WWW / "app.css").read_text(encoding="utf-8")
SOURCES = [WWW / "index.html", *sorted((WWW / "js").glob("*.js"))]


# ---------------------------------------------------------------- colour contrast (WCAG 1.4.3, 1.4.11)
def _block(start: str) -> dict[str, str]:
    """The custom properties set in the rule that opens with `start`."""
    body = CSS[CSS.index(start) + len(start) :]
    body = body[: body.index("}")]
    return {m[1]: m[2].strip() for m in re.finditer(r"(--[\w-]+)\s*:\s*([^;]+);", body)}


LIGHT = _block(":root {")
DARK = {**LIGHT, **_block(':root[data-theme="dark"] {')}
THEMES = {"light": LIGHT, "dark": DARK}


def _rgba(value: str) -> tuple[float, float, float, float]:
    value = value.strip()
    if value.startswith("#"):
        h = value[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0)
    m = re.fullmatch(r"rgba?\(([^)]+)\)", value)
    assert m, f"unknown colour {value!r}"
    parts = [float(p) for p in re.split(r"[,\s/]+", m[1].strip()) if p]
    return (parts[0], parts[1], parts[2], parts[3] if len(parts) > 3 else 1.0)


def _over(top, base):
    """`top` (with alpha) painted over the opaque `base`."""
    a = top[3]
    return tuple(top[i] * a + base[i] * (1 - a) for i in range(3)) + (1.0,)


def _colour(spec, tokens):
    """A token name, a literal colour, or (colour, percent, base): colour at that strength over base."""
    if isinstance(spec, tuple):
        top, pct, base = spec
        r, g, b, _ = _colour(top, tokens)
        return _over((r, g, b, pct / 100), _colour(base, tokens))
    value = tokens[spec] if spec.startswith("--") else spec
    colour = _rgba(value)
    return colour if colour[3] == 1 else _over(colour, _colour("--card", tokens))


def _luminance(colour) -> float:
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(colour[0]) + 0.7152 * lin(colour[1]) + 0.0722 * lin(colour[2])


def contrast(fg, bg, tokens) -> float:
    a, b = _luminance(_colour(fg, tokens)), _luminance(_colour(bg, tokens))
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def test_contrast_formula():
    assert round(contrast("#000000", "#ffffff", LIGHT), 1) == 21.0
    assert round(contrast("#777777", "#ffffff", LIGHT), 2) == 4.48


# Text on the background it is really used on. A tint is (colour, percent, what it lies over).
TEXT_PAIRS = [
    ("--text", "--bg"),
    ("--text", "--card"),
    ("--text", "--sec-bg"),
    ("--text", "--hover"),
    ("--text-2", "--bg"),
    ("--text-2", "--card"),
    # Secondary text on a grey band or a tint uses the pill colour.
    ("--pill-text", "--sec-bg"),
    ("--pill-text", ("--text-2", 14, "--card")),
    ("--pill-text", ("--text-2", 14, "--bg")),
    ("--pill-text", "--chip-on"),
    # Links, tabs, text buttons, chips that are on.
    ("--primary-text", "--card"),
    ("--primary-text", "--bg"),
    ("--primary-text", "--sec-bg"),
    ("--primary-text", "--chip-on"),
    ("--primary-text", "--hover"),
    # Pills and alert rows: text on a 12 to 14 % tint.
    ("--error-text", "--card"),
    ("--error-text", "--bg"),
    ("--error-text", ("--error", 14, "--card")),
    ("--warning-text", "--card"),
    ("--warning-text", "--bg"),
    ("--warning-text", ("--warning", 14, "--card")),
    ("--success-text", "--card"),
    ("--success-text", ("--success", 14, "--card")),
    ("--success-text", ("--success", 14, "--sec-bg")),
    ("--text", ("--error", 12, "--bg")),
    ("--text", ("--warning", 12, "--bg")),
    ("--text", ("--info", 12, "--bg")),
    # Search hits.
    ("--text", ("--warning", 35, "--card")),
    # Filled buttons, badges, the snackbar.
    ("--primary-ink", "--primary-fill"),
    ("#ffffff", "--primary-fill"),
    ("#000000", "--warning"),
    ("--card", "--snackbar"),
    ("--snack-action", "--snackbar"),
]

# Things that are not text need 3:1: the focus ring, field borders in focus, icons that carry meaning.
GRAPHIC_PAIRS = [
    ("--primary-text", "--card"),
    ("--primary-text", "--bg"),
    ("--primary-text", "--sec-bg"),
    ("--primary-text", "--chip-on"),
    ("--state-icon", "--card"),
    ("--text-2", "--card"),
    ("--text-2", "--sec-bg"),
]


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("pair", TEXT_PAIRS, ids=str)
def test_text_contrast_is_aa(theme, pair):
    ratio = contrast(pair[0], pair[1], THEMES[theme])
    assert ratio >= 4.5, f"{pair[0]} on {pair[1]} in the {theme} theme is {ratio:.2f}:1"


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("pair", GRAPHIC_PAIRS, ids=str)
def test_graphic_contrast_is_3_to_1(theme, pair):
    ratio = contrast(pair[0], pair[1], THEMES[theme])
    assert ratio >= 3, f"{pair[0]} on {pair[1]} in the {theme} theme is {ratio:.2f}:1"


# Anything that turns grey under the mouse (background: var(--hover)) must keep its secondary text at 4.5:1.
# --text-2 on the light hover grey is 4.4:1, so those rules swap it for --hover-text-2.
HOVER_BASES = ("--card", "--bg")


def _on_hover(fg: str, base: str, tokens) -> float:
    bg = _over(_rgba(tokens["--hover"]), _colour(base, tokens))
    a, b = _luminance(_colour(fg, tokens)), _luminance(bg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("base", HOVER_BASES)
@pytest.mark.parametrize("fg", ("--text", "--hover-text-2", "--primary-text"))
def test_text_on_a_hovered_row_is_aa(theme, base, fg):
    ratio = _on_hover(fg, base, THEMES[theme])
    assert ratio >= 4.5, f"{fg} on a hovered row over {base} in the {theme} theme is {ratio:.2f}:1"


def test_plain_secondary_text_fails_on_light_hover():
    """The reason --hover-text-2 exists. If this starts passing, the token can go."""
    assert _on_hover("--text-2", "--card", LIGHT) < 4.5


def test_every_hover_background_swaps_secondary_text():
    swap = re.search(r":is\(([^{}]+)\):hover \{ --text-2: var\(--hover-text-2\); \}", CSS)
    assert swap, "the rule that sets --text-2 on hovered rows is gone"
    covered = {s.strip() for s in swap[1].split(",")}
    missing = []
    for m in re.finditer(r"([^{};]+)\{([^{}]*)\}", CSS):
        if "background: var(--hover)" not in m[2]:
            continue
        for part in (p.strip() for p in m[1].split(",")):
            if part.endswith(":hover") and part[: -len(":hover")] not in covered:
                missing.append(part)
    assert not missing, f"add these to the :is(...) list that sets --text-2 on hover: {missing}"


def test_both_dark_blocks_match():
    """The system-dark block and the picked-dark block must set the same values."""
    auto = _block(':root:not([data-theme="light"]) {')
    picked = _block(':root[data-theme="dark"] {')
    assert auto == picked


# The plain state colours fail as text on a light card. Text uses the *-text tokens.
BRIGHT = ("primary", "warning", "error", "success", "info")
# Icons and dots that sit next to a word saying the same thing.
ICON_RULES = (".mdi", ".logo", ".state-ic", ".src-ic", ".room-dot", ".wall-state", ".cm-badge", "::before", "::after")


def test_css_text_never_uses_a_bright_state_colour():
    bad = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", CSS):
        selector, body = m[1].strip(), m[2]
        if not re.search(rf"(?<![\w-])color:\s*var\(--({'|'.join(BRIGHT)})\)", body):
            continue
        parts = [p.strip() for p in selector.split(",")]
        if not all(
            p.endswith(ICON_RULES)
            or any(p.endswith(f"{i}.{s}") for i in ICON_RULES for s in ("warn", "bad", "ok", "off"))
            for p in parts
        ):
            bad.append(selector)
    assert not bad, f"use the matching --*-text token for text in: {bad}"


def test_inline_text_never_uses_a_bright_state_colour():
    bad = []
    for path in SOURCES:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for m in re.finditer(rf"<(\w+)([^<>]*?)style=\"color:\s*var\(--({'|'.join(BRIGHT)})\)", line):
                if "state-ic" not in m[2]:
                    bad.append(f"{path.name}:{n} <{m[1]}> --{m[3]}")
    assert not bad, f"use the matching --*-text token: {bad}"


def test_focus_ring_uses_the_dark_blue():
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", CSS):
        if ":focus" in m[1] and re.search(r"(outline|border-color|box-shadow):[^;]*var\(--primary\)", m[2]):
            raise AssertionError(f"focus style under 3:1 on a light card: {m[1].strip()}")


# ---------------------------------------------------------------- names and roles (WCAG 4.1.2, 1.3.1)
NAMED = ("aria-label", "aria-labelledby", "title=", "data-t=", "data-ta=")


def _open_tags(text: str, tag: str):
    """Each `<tag ...>` opening tag with the markup up to its closing tag (template parts included)."""
    for m in re.finditer(rf"<{tag}\b", text):
        end = text.find(f"</{tag}>", m.start())
        if end < 0:
            continue
        chunk = text[m.start() : end]
        depth, i, close = 0, 0, -1
        while i < len(chunk):
            two = chunk[i : i + 2]
            if two == "${":
                depth += 1
                i += 2
                continue
            if chunk[i] == "}" and depth:
                depth -= 1
            elif chunk[i] == ">" and not depth:
                close = i
                break
            i += 1
        if close > 0:
            yield chunk[: close + 1], chunk[close + 1 :]


def _has_text(inner: str) -> bool:
    """Something a screen reader can read: a word, a translated string or a value, not only an icon."""
    rest = re.sub(r"\$\{ic\([^)]*\)\}", "", inner)
    rest = re.sub(r"<span data-i=\"[^\"]*\"></span>", "", rest)
    rest = re.sub(r"<[^<>$]*>", "", rest)
    return bool(rest.strip())


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_every_button_has_a_name(path):
    text = path.read_text(encoding="utf-8")
    bad = []
    for tag in ("button", "summary"):
        for opening, inner in _open_tags(text, tag):
            # The confirm dialog's OK button gets its text when the dialog opens.
            if any(k in opening for k in NAMED) or _has_text(inner) or 'id="cOk"' in opening:
                continue
            bad.append(opening[:120])
    assert not bad, f"controls with only an icon need an aria-label: {bad}"


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_icon_buttons_are_labelled(path):
    text = path.read_text(encoding="utf-8")
    bad = [
        o[:120]
        for tag in ("button", "summary", "a")
        for o, _ in _open_tags(text, tag)
        if 'class="icon-btn' in o and not any(k in o for k in NAMED) and "${" not in o.split('class="icon-btn')[1]
    ]
    assert not bad, f"icon buttons without a name: {bad}"


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_header_cells_have_scope(path):
    text = path.read_text(encoding="utf-8")
    bad = [m[0] for m in re.finditer(r"<th\b[^>]*>", text) if "scope=" not in m[0]]
    assert not bad, f'<th> needs scope="col" or scope="row": {bad[:5]}'


def test_chip_groups_are_named():
    """A row of toggle chips is a named group, so a screen reader says what the choice is about."""
    bad = []
    for path in SOURCES:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for m in re.finditer(r'<div class="chips[^"]*"([^>]*)>', line):
                if 'role="group"' not in m[1] or "aria-label" not in m[1]:
                    bad.append(f"{path.name}:{n}")
    assert not bad, f'give these <div class="chips"> role="group" and an aria-label: {bad}'


def test_dialogs_are_labelled():
    html = (WWW / "index.html").read_text(encoding="utf-8")
    dialogs = re.findall(r"<dialog\b[^>]*>", html)
    assert dialogs
    assert all("aria-labelledby=" in d for d in dialogs)


def test_live_regions_and_landmarks():
    html = (WWW / "index.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in html
    assert html.count("<h1") == 1
    assert re.search(r'id="snack"[^>]*role="status"', html)
    assert re.search(r'id="conn"[^>]*role="alert"', html)
    assert "<main" in html and 'class="skip"' in html


def test_reduced_motion_is_respected():
    assert (
        "@media (prefers-reduced-motion: reduce) { *, *::before, *::after { transition: none !important; animation: none !important; } }"
        in CSS
    )
    # Scripted smooth scrolling goes through glide(), which turns it off for reduced motion.
    for path in sorted((WWW / "js").glob("*.js")):
        text = path.read_text(encoding="utf-8")
        assert 'behavior: "smooth"' not in text.replace('calmMotion() ? "auto" : "smooth"', ""), path.name


# ---------------------------------------------------------------- target size (WCAG 2.5.8)
def test_small_text_controls_get_a_24px_pointer_area():
    area = '{ content: ""; position: absolute; left: 50%; top: 50%; width: max(100%, 24px); height: max(100%, 24px); transform: translate(-50%, -50%); }'
    rule = next((m[1] for m in re.finditer(r"([^{};]+)\{([^{}]*)\}", CSS) if area[1:-1].strip() == m[2].strip()), None)
    assert rule, "the 24px pointer-area rule is gone"
    parts = [p.strip() for p in rule.split("*/")[-1].split(",")]
    for selector in (".term::before", ".ib-link::before", ".link-btn::before", ".dt td > a[data-open]::before"):
        assert selector in parts
    # The area is placed against its own control.
    holder = next(
        m[1]
        for m in re.finditer(r"([^{};]+)\{([^{}]*)\}", CSS)
        if m[2].strip() == "position: relative;" and ".link-btn" in m[1]
    )
    assert {p.strip() + "::before" for p in holder.split("*/")[-1].split(",")} == set(parts)


def test_bulk_dialog_tick_boxes_have_labels():
    """Each tick box sits in a label that fills its cell, and the device name is a label for it."""
    boot = (WWW / "js" / "boot.js").read_text(encoding="utf-8")
    assert '<td class="cb"><label><input type="checkbox" id="bulkPick${i}"' in boot
    assert '<label class="name" for="bulkPick${i}">' in boot
    assert re.search(r"\.dt\.bulk \.cb label \{[^}]*height: 44px; padding-left: 24px;", CSS)
