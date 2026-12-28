"""Build the GitHub Pages site: the guide from docs/guide/*.md, the device ratings page and
the translation progress page.

Usage:
    python scripts/build_site.py [--offline] [OUTPUT_DIR]    default: _site

The guide is plain Markdown so it reads on GitHub too; links between pages use `Page.md`
and images use `../images/name.png`. The ratings page is built from
z2m_tracker/app/community_ratings.json with the thresholds in community.py, so the site
and the app always agree on what a verdict is. Standard library only, no build step.

Each rated model links to its Zigbee2MQTT device page, and gets a type (motion sensor,
plug, ...) from that page's exposes and description, using the app's own kind_of() from
naming.py. site/categories.json overrides the type for a model where that guess is wrong.
Pass --offline to skip the Zigbee2MQTT lookups: models still link, but have no type.

The translations page counts, per language, how many English keys each of the three sets of
language files has. The app options are YAML; options_yaml() reads the small subset those
files use, so the build needs no YAML package.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "z2m_tracker" / "app"))

import community  # noqa: E402 - needs the path above
import firmware_reports  # noqa: E402
import naming  # noqa: E402 - needs the path above

GUIDE = ROOT / "docs" / "guide"
IMAGES = ROOT / "docs" / "images"
ASSETS = ROOT / "site"
FONTS = ROOT / "z2m_tracker" / "app" / "www" / "fonts"
RATINGS = ROOT / "z2m_tracker" / "app" / "community_ratings.json"
I18N = ROOT / "z2m_tracker" / "app" / "www" / "i18n" / "en.json"
CATEGORY_OVERRIDES = ASSETS / "categories.json"
Z2M_DEVICES = "https://www.zigbee2mqtt.io/devices/"

SITE_URL = "https://tempus2016.github.io/z2m-device-tracker/"
REPO_URL = "https://github.com/tempus2016/z2m-device-tracker"
RATE_URL = f"{REPO_URL}/issues/new?template=device_rating.yml"
TITLE = "Shepherd"
RATINGS_TITLE = "Device ratings"
TRANSLATIONS_TITLE = "Translations"
TRANSLATE_URL = f"{REPO_URL}/blob/main/CONTRIBUTING.md#translations"
REVIEW_URL = f"{REPO_URL}/blob/main/CONTRIBUTING.md#reviewing-a-machine-translation"
# Keys filled by machine and not yet checked by a person, written by scripts/i18n_fill.py:
# a JSON list of keys per language, one folder per set of language files (same order).
MACHINE_RECORDS = "z2m_tracker/app/www/i18n/machine"
MACHINE_FOLDERS = ("", "options", "integration")
# The three sets of language files: (label, folder from the repo root, suffix, plural forms).
TRANSLATION_AREAS = (
    ("Sidebar and cards", "z2m_tracker/app/www/i18n", ".json", True),
    ("App options", "z2m_tracker/translations", ".yaml", False),
    ("Integration", "custom_components/z2m_tracker/translations", ".json", False),
)
PLURAL_FORMS = {"zero", "one", "two", "few", "many", "other"}
MISSING_SHOWN = 200


# ------------------------------------------------------------------ Markdown


def slug(page: str) -> str:
    """The output file for a guide page: Home is the front page, the rest lower-case."""
    return "index.html" if page == "Home" else page.lower() + ".html"


def anchor(text: str) -> str:
    """GitHub's heading anchor: lower-case, punctuation dropped, spaces to hyphens."""
    text = re.sub(r"<[^>]+>", "", text).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def _href(target: str) -> str:
    if target.startswith(SITE_URL):
        return target[len(SITE_URL) :] or "index.html"
    if target.startswith("../images/"):
        return "images/" + target[len("../images/") :]
    page = re.match(r"^([A-Za-z0-9-]+)\.md(#.*)?$", target)
    if page:
        return slug(page.group(1)) + (page.group(2) or "")
    return target


def _emphasis(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"<em>\1</em>", text)
    return re.sub(r"(?<![\w/])_([^_\s][^_]*?)_(?!\w)", r"<em>\1</em>", text)


def inline(text: str) -> str:
    """Inline Markdown to HTML. Code spans, images and link targets are set aside first, so
    emphasis never changes what's inside them."""
    held: list[str] = []

    def hold(markup: str) -> str:
        held.append(markup)
        return f"\x00{len(held) - 1}\x00"

    def image(m: re.Match) -> str:
        return hold(f'<img src="{html.escape(_href(m.group(2)))}" alt="{m.group(1)}" loading="lazy">')

    def link(m: re.Match) -> str:
        href = _href(html.unescape(m.group(2)))
        extra = ' rel="noopener"' if href.startswith("http") else ""
        return hold(f'<a href="{html.escape(href)}"{extra}>') + m.group(1) + hold("</a>")

    text = re.sub(r"`([^`]+)`", lambda m: hold(f"<code>{html.escape(m.group(1))}</code>"), text)
    text = html.escape(text, quote=False)
    text = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", image, text)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, text)
    text = _emphasis(text)
    while "\x00" in text:
        text = re.sub(r"\x00(\d+)\x00", lambda m: held[int(m.group(1))], text)
    return text


def _table(rows: list[str]) -> str:
    def cells(row: str) -> list[str]:
        row = row.strip()
        row = row[1:] if row.startswith("|") else row
        row = row[:-1] if row.endswith("|") else row
        return [c.strip() for c in re.split(r"(?<!\\)\|", row)]

    head, body = cells(rows[0]), [cells(r) for r in rows[2:]]
    parts = ['<div class="table"><table><thead><tr>']
    parts += [f"<th>{inline(c)}</th>" for c in head]
    parts.append("</tr></thead><tbody>")
    for row in body:
        parts.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in row) + "</tr>")
    parts.append("</tbody></table></div>")
    return "".join(parts)


def markdown(text: str) -> tuple[str, str, list[tuple[str, str]]]:
    """The page title, its HTML and its (anchor, heading) list for the contents."""
    lines = text.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    title = ""
    toc: list[tuple[str, str]] = []
    para: list[str] = []
    i = 0

    def flush() -> None:
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush()
            i += 1
            continue
        if stripped.startswith("```"):
            flush()
            lang = stripped[3:].strip()
            code: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            cls = f' class="language-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(code))}</code></pre>")
            i += 1
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            flush()
            level, content = len(heading.group(1)), heading.group(2).strip()
            if level == 1 and not title:
                title = re.sub(r"[*`]", "", content)
                out.append(f"<h1>{inline(content)}</h1>")
            else:
                ident = anchor(content)
                if level == 2:
                    toc.append((ident, re.sub(r"[*`]", "", content)))
                out.append(f'<h{level} id="{ident}"><a class="anchor" href="#{ident}">{inline(content)}</a></h{level}>')
            i += 1
            continue
        if stripped.startswith("<"):
            # Raw HTML block from the wiki (a centred screenshot). Our own files, so trusted.
            flush()
            out.append(stripped)
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|?\s*:?-{3,}", lines[i + 1].strip()):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i])
                i += 1
            out.append(_table(rows))
            continue
        if stripped.startswith(">"):
            flush()
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip())
                i += 1
            out.append(f"<blockquote><p>{inline(' '.join(quote))}</p></blockquote>")
            continue
        item = re.match(r"^([-*]|\d+\.)\s+(.*)$", stripped)
        if item:
            flush()
            tag = "ol" if item.group(1)[0].isdigit() else "ul"
            items: list[str] = []
            while i < len(lines):
                m = re.match(r"^([-*]|\d+\.)\s+(.*)$", lines[i].strip())
                if m and (m.group(1)[0].isdigit()) == (tag == "ol"):
                    items.append(m.group(2))
                elif lines[i].startswith(("  ", "\t")) and lines[i].strip() and items:
                    items[-1] += " " + lines[i].strip()
                else:
                    break
                i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{inline(t)}</li>" for t in items) + f"</{tag}>")
            continue
        if stripped in ("---", "***"):
            flush()
            out.append("<hr>")
            i += 1
            continue
        para.append(stripped)
        i += 1
    flush()
    return title, "\n".join(out), toc


# ------------------------------------------------------------------ layout


def sidebar() -> list[tuple[str, list[tuple[str, str]]]]:
    """Navigation groups from docs/guide/_Sidebar.md. build() adds the ratings and translations pages."""
    groups: list[tuple[str, list[tuple[str, str]]]] = []
    for line in (GUIDE / "_Sidebar.md").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        group = re.match(r"^\*\*(.+)\*\*$", line)
        link = re.match(r"^- \[([^\]]+)\]\(([^)]+)\)$", line)
        if group:
            groups.append((group.group(1), []))
        elif link and groups:
            groups[-1][1].append((link.group(1), _href(link.group(2))))
    return groups


def page(title: str, body: str, current: str, nav: list, toc: list | None = None, description: str = "") -> str:
    side = []
    for name, links in nav:
        side.append(f'<p class="nav-group">{html.escape(name)}</p><ul>')
        for label, href in links:
            here = ' aria-current="page"' if href == current else ""
            side.append(f'<li><a href="{html.escape(href)}"{here}>{html.escape(label)}</a></li>')
        side.append("</ul>")
    contents = ""
    if toc and len(toc) > 2:
        contents = (
            '<nav class="toc" aria-label="On this page"><p class="nav-group">On this page</p><ul>'
            + "".join(f'<li><a href="#{a}">{html.escape(t)}</a></li>' for a, t in toc)
            + "</ul></nav>"
        )
    full_title = TITLE if title == TITLE else f"{title} · {TITLE}"
    ratings_here = ' aria-current="page"' if current == "ratings.html" else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(full_title)}</title>
<meta name="description" content="{html.escape(description or "History, health checks and alerts for every Zigbee device.")}">
<link rel="icon" href="icon.png">
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="top">
  <button class="menu" type="button" aria-label="Menu" aria-expanded="false" aria-controls="side">
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18v2H3zm0 5h18v2H3zm0 5h18v2H3z"/></svg>
  </button>
  <a class="brand" href="index.html"><img src="icon.png" alt="" width="28" height="28">{TITLE}</a>
  <nav class="top-links">
    <a href="ratings.html"{ratings_here}>{RATINGS_TITLE}</a>
    <a class="github" href="{REPO_URL}" rel="noopener">GitHub</a>
  </nav>
</header>
<div class="layout">
  <aside class="side" id="side"><nav aria-label="Guide">{"".join(side)}</nav></aside>
  <main class="content">
{body}
  </main>
  {contents}
</div>
<footer class="foot">
  <a href="{REPO_URL}" rel="noopener">{TITLE} on GitHub</a> ·
  <a href="{REPO_URL}/issues/new/choose" rel="noopener">Report a problem</a> ·
  <a href="{REPO_URL}/edit/main/docs/guide" rel="noopener">Improve this guide</a> ·
  <a href="translations.html">Help translate</a>
</footer>
<script src="site.js"></script>
</body>
</html>
"""


# ------------------------------------------------------------------ ratings


def tag_labels() -> dict[str, str]:
    strings = json.loads(I18N.read_text(encoding="utf-8"))
    return {t: strings.get(f"community.tag.{t}", t.replace("_", " ").capitalize()) for t in community.TAGS}


def _num(value, unit: str = "", digits: int = 1) -> str:
    if value is None:
        return "–"
    text = f"{value:.{digits}f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)
    return text + unit


def _date(value: str | None) -> str:
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%-d %b %Y")
    except ValueError:
        return html.escape(value)


# ------------------------------------------------------------------ Zigbee2MQTT device pages

# naming.kind_of() gives short kinds for device names; the site shows a fuller label.
CATEGORY_LABELS = {
    "Leak": "Leak sensor",
    "Smoke": "Smoke alarm",
    "Gas": "Gas sensor",
    "CO": "CO alarm",
    "Motion": "Motion sensor",
    "Presence": "Presence sensor",
    "Door": "Contact sensor",
    "Vibration": "Vibration sensor",
    "Thermostat": "Thermostat",
    "Blind": "Blind or curtain",
    "Lock": "Lock",
    "Fan": "Fan",
    "Bulb": "Light",
    "Button": "Button or remote",
    "Plug": "Plug or relay",
    "Switch": "Switch",
    "Temp": "Temperature sensor",
    "Air": "Air quality sensor",
    "Light sensor": "Light sensor",
    "Repeater": "Repeater",
}
OTHER = "Other"


def z2m_url(model: str) -> str:
    """The Zigbee2MQTT docs page for a model: spaces, slashes, colons and bars become underscores."""
    return Z2M_DEVICES + urllib.parse.quote(re.sub(r"[/| :]", "_", model.strip())) + ".html"


def fetch_page(url: str) -> tuple[int, str]:
    """The status and text of a page; status 0 when it can't be reached."""
    request = urllib.request.Request(url, headers={"User-Agent": "z2m-tracker-site-build"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 - fixed https URL
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        return err.code, ""
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, ""


def _row(page_text: str, name: str) -> str:
    match = re.search(rf"<tr><td>{name}</td><td>([^<]*)", page_text)
    return html.unescape(match.group(1)).strip() if match else ""


def category_from_page(page_text: str, model: str) -> str:
    """The device type from a Zigbee2MQTT device page's Exposes and Description rows."""
    exposes = _row(page_text, "Exposes")
    # "light (state, brightness), power" -> light, state, brightness, power
    features = [f.strip() for f in re.split(r"[,()]", exposes) if f.strip()]
    kind = naming.kind_of({"features": features, "description": _row(page_text, "Description"), "model": model})
    return CATEGORY_LABELS.get(kind or "", OTHER)


def device_info(models: dict, fetch=fetch_page, offline: bool = False) -> dict[str, dict]:
    """Per rated model: its Zigbee2MQTT page link (None if Zigbee2MQTT has no page) and type."""
    overrides = json.loads(CATEGORY_OVERRIDES.read_text(encoding="utf-8")) if CATEGORY_OVERRIDES.exists() else {}

    def one(item: tuple[str, dict]) -> tuple[str, dict]:
        key, m = item
        url = z2m_url(str(m.get("model") or ""))
        category = OTHER
        if not offline:
            status, text = fetch(url)
            if status == 404:
                url = None
            elif status == 200:
                category = category_from_page(text, str(m.get("model") or ""))
        return key, {"url": url, "category": overrides.get(key, category)}

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(pool.map(one, models.items()))


VERDICT_LABEL = {"recommend": "Recommend", "ok": "It's OK", "avoid": "Avoid"}
VERDICT_TITLE = {"recommended": "Recommended", "mixed": "Mixed", "avoid": "Avoid"}


def _comment_meta(comment: dict) -> str:
    parts = [VERDICT_LABEL.get(comment.get("verdict"), "")]
    if comment.get("firmware"):
        parts.append("firmware " + html.escape(str(comment["firmware"])))
    if comment.get("date"):
        parts.append(_date(comment["date"]))
    return " · ".join(p for p in parts if p)


def model_card(key: str, m: dict, labels: dict[str, str], info: dict | None = None) -> str:
    info = info or {}
    counts = m.get("counts") or {}
    total = sum(counts.values()) or 1
    vendor, model = str(m.get("vendor") or ""), str(m.get("model") or "")
    verdict = m.get("verdict")
    badge = (
        f'<span class="badge {verdict}">{VERDICT_TITLE.get(verdict, verdict)}</span>'
        if verdict
        else '<span class="badge early">Early</span>'
    )
    bar = "".join(
        f'<span class="seg {v}" style="width:{counts.get(v, 0) / total * 100:.1f}%"></span>' for v in community.VERDICTS
    )
    votes = " · ".join(f"{counts.get(v, 0)} {VERDICT_LABEL[v].lower()}" for v in community.VERDICTS if counts.get(v))
    tags = sorted(
        (m.get("tags") or {}).items(),
        key=lambda kv: (-kv[1], community.TAGS.index(kv[0]) if kv[0] in community.TAGS else 99),
    )
    chips = "".join(
        f'<span class="chip {"good" if t in community.POSITIVE_TAGS else "bad"}">{html.escape(labels.get(t, t))}'
        f"{f' <b>{n}</b>' if n > 1 else ''}</span>"
        for t, n in tags
        if t in labels
    )
    stats = m.get("stats") or {}
    facts = []
    if stats.get("samples"):
        facts += [
            ("Uptime", _num(stats.get("uptime"), "%", 2)),
            ("Drop-outs a month", _num(stats.get("dropouts_per_month"))),
            ("Median link quality", _num(stats.get("lqi"), "", 0)),
            ("Battery life", _num(stats.get("battery_months"), " months")),
        ]
    if m.get("best_firmware"):
        facts.append(("Best firmware", html.escape(str(m["best_firmware"]))))
    if m.get("adapters"):
        facts.append(("Adapters", html.escape(", ".join(map(str, m["adapters"])))))
    stats_html = ""
    if facts:
        note = f' <span class="muted">from {stats["samples"]} with stats</span>' if stats.get("samples") else ""
        measured = f'<p class="facts-note">Measured by the tracker,{note}</p>' if note else ""
        stats_html = (
            '<dl class="facts">'
            + "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)
            + "</dl>"
            + measured
        )
    comments = ""
    if m.get("comments"):
        quotes = "".join(
            f'<blockquote class="quote {html.escape(str(c.get("verdict") or ""))}"><p>{html.escape(str(c.get("text") or ""))}</p>'
            f"<footer>{_comment_meta(c)}</footer></blockquote>"
            for c in m["comments"]
        )
        n = len(m["comments"])
        comments = f"<details><summary>{n} comment{'s' if n != 1 else ''}</summary>{quotes}</details>"
    category = info.get("category") or OTHER
    search = html.escape(f"{vendor} {model} {category}".lower())
    title = html.escape(model)
    if info.get("url"):
        title = (
            f'<a href="{html.escape(info["url"])}" rel="noopener" title="Open the Zigbee2MQTT page for {title}">{title}'
            '<svg class="ext" viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3v2h3.59l-9.83 9.83 1.41 1.41L19 6.41V10h2V3zm5 16H5V5h7V3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7h-2z"/></svg></a>'
        )
    reports = int(m.get("reports") or 0)
    return f"""<article class="model" id="{html.escape(key.replace("|", "-"))}" data-search="{search}" data-verdict="{verdict or "early"}" data-reports="{reports}" data-latest="{html.escape(str(m.get("latest") or ""))}" data-share="{counts.get("recommend", 0) / total:.3f}" data-category="{html.escape(category)}">
  <header><div><p class="vendor">{html.escape(vendor)} · {html.escape(category)}</p><h3>{title}</h3></div>{badge}</header>
  <div class="bar" role="img" aria-label="{html.escape(votes)}">{bar}</div>
  <p class="votes">{reports} report{"s" if reports != 1 else ""}: {html.escape(votes)}</p>
  {f'<div class="chips">{chips}</div>' if chips else ""}
  {stats_html}
  {comments}
</article>"""


def firmware_section(data: dict) -> str:
    """The firmware reports as a table, or nothing while there are none."""
    strings = json.loads(I18N.read_text(encoding="utf-8"))
    rows = []
    for model in firmware_reports.models(data).values():
        name = html.escape(f"{model.get('vendor') or ''} {model.get('model') or ''}".strip())
        for r in firmware_reports.results(model):
            build = f" ({html.escape(r['build'])})" if r["build"] else ""
            broke = ", ".join(f"{html.escape(strings[f'fwreport.fault.{f}'])} ({n})" for f, n in r["faults"].items())
            rows.append(
                f"<tr><td>{name}</td><td>{html.escape(r['version'])}{build}</td>"
                f"<td>{r['worked']}</td><td>{r['broke']}</td><td>{broke}</td></tr>"
            )
    if not rows:
        return ""
    return f"""<h2 id="firmware"><a class="anchor" href="#firmware">Firmware updates</a></h2>
<p>How each update went for the people who installed it. Every number is a count of people, so a small one says little.</p>
<div class="table"><table><thead><tr><th>Model</th><th>Version</th><th>Worked for</th><th>Broke something for</th><th>What broke</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
"""


def ratings_page(data: dict, nav: list, info: dict[str, dict] | None = None) -> str:
    labels = tag_labels()
    models = data.get("models") or {}
    info = (
        info
        if info is not None
        else {k: {"url": z2m_url(str(m.get("model") or "")), "category": OTHER} for k, m in models.items()}
    )
    minimum = int(data.get("min_reports") or community.MIN_REPORTS)
    groups: dict[str, list[tuple[str, dict]]] = {"recommended": [], "avoid": [], "mixed": [], "early": []}
    for key, m in models.items():
        groups[m.get("verdict") if m.get("verdict") in groups else "early"].append((key, m))

    def order(items: list[tuple[str, dict]]) -> list[tuple[str, dict]]:
        return sorted(
            items,
            key=lambda kv: (
                -int(kv[1].get("reports") or 0),
                str(kv[1].get("vendor")).lower(),
                str(kv[1].get("model")).lower(),
            ),
        )

    def section(ident: str, title: str, intro: str, items: list, empty: str) -> str:
        cards = "".join(model_card(k, m, labels, info.get(k)) for k, m in order(items))
        inner = f'<div class="models">{cards}</div>' if items else f'<p class="empty">{empty}</p>'
        count = f' <span class="count">{len(items)}</span>' if items else ""
        return f'<section class="group" data-group="{ident}"><h2 id="{ident}"><a class="anchor" href="#{ident}">{title}</a>{count}</h2><p>{intro}</p>{inner}<p class="no-match" hidden>No model here matches your search.</p></section>'

    reports = sum(int(m.get("reports") or 0) for m in models.values())
    found: dict[str, int] = {}
    for k in models:
        cat = (info.get(k) or {}).get("category") or OTHER
        found[cat] = found.get(cat, 0) + 1
    kinds = sorted(found, key=lambda c: (c == OTHER, c))
    type_options = "".join(f'<option value="{html.escape(c)}">{html.escape(c)} ({found[c]})</option>' for c in kinds)
    type_filter = (
        f'<label><span class="sr">Device type</span><select id="type"><option value="">All types</option>{type_options}</select></label>'
        if len(kinds) > 1
        else ""
    )
    not_yet = f"No model has {minimum} reports yet."
    body = f"""<h1>{RATINGS_TITLE}</h1>
<p class="lede">What Zigbee2MQTT users think of the devices they own, from {reports} report{"s" if reports != 1 else ""} on {len(models)} model{"s" if len(models) != 1 else ""}. Use it before you buy. Last rebuilt {_date(data.get("updated"))}.</p>
<div class="cta">
  <p><strong>Got Zigbee devices?</strong> Rate them from the Shepherd sidebar (<a href="community-ratings.html">how</a>), or use the <a href="{RATE_URL}" rel="noopener">rating form</a> on GitHub. It takes about a minute, and a model needs {minimum} reports before it gets a verdict.</p>
</div>
<div class="filters" hidden>
  <label class="search"><span class="sr">Search models</span><input type="search" id="q" placeholder="Search vendor, model or type" autocomplete="off"></label>
  {type_filter}
  <label><span class="sr">Sort</span><select id="sort">
    <option value="reports">Most reports</option>
    <option value="share">Most recommended</option>
    <option value="name">Name</option>
    <option value="latest">Newest report</option>
  </select></label>
</div>
{section("recommended", "Recommended", f"At least {minimum} reports, and {round(community.RECOMMEND_SHARE * 100)}% or more of people recommend it.", groups["recommended"], not_yet + " Models move here as reports come in.")}
{section("avoid", "Avoid", f"At least {minimum} reports, with {community.AVOID_MIN} or more people and {round(community.AVOID_SHARE * 100)}% or more saying avoid. Read the comments: a firmware update sometimes fixes it.", groups["avoid"], not_yet)}
{section("mixed", "Mixed", f"At least {minimum} reports, but people don't agree.", groups["mixed"], not_yet) if groups["mixed"] else ""}
{section("early", "Early reports", f"Fewer than {minimum} reports, so no verdict yet. One person's view, not the community's.", groups["early"], "None.")}
{firmware_section(data)}<h2 id="about"><a class="anchor" href="#about">About the ratings</a></h2>
<p>Each rating is a public GitHub issue, released under <a href="https://creativecommons.org/publicdomain/zero/1.0/" rel="noopener">CC0</a>. A bot checks it, and once a week the reports are rebuilt into <a href="{REPO_URL}/blob/main/z2m_tracker/app/community_ratings.json" rel="noopener"><code>community_ratings.json</code></a>, keeping each person's newest report per model. This page and the app read that same file. Each model links to its <a href="https://www.zigbee2mqtt.io/supported-devices/" rel="noopener">Zigbee2MQTT device page</a>, and its type comes from what that page says the device exposes. The stats are measured by each reporter's tracker, not typed in: uptime over 30 days, drop-outs a month, median link quality and battery life between changes. See <a href="community-ratings.html">Community ratings</a> for what's shared and how. <a href="{REPO_URL}/issues?q=label%3Arating" rel="noopener">All rating issues</a>.</p>
"""
    return page(
        RATINGS_TITLE,
        body,
        "ratings.html",
        nav,
        description="Zigbee devices that Zigbee2MQTT users recommend, and ones to avoid.",
    )


# ------------------------------------------------------------------ translations


def options_yaml(text: str) -> dict:
    """The nested keys of an app options file, without a YAML package.

    Reads only what those files use: `key:` and `key: value` lines nested by spaces, plus
    blank lines, comments and block text (`key: |`). Anything else raises ValueError, so a
    file this can't read fails the build instead of being counted wrong.
    """
    root: dict = {}
    stack: list[tuple[int, dict]] = [(-1, root)]
    block: int | None = None  # indent of the key whose block text is being skipped
    last: tuple[int, dict, str] | None = None  # the last key that had no value
    for number, raw in enumerate(text.splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#") or raw.strip() == "---":
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if block is not None:
            if indent > block:
                continue
            block = None
        match = re.match(r"^( *)([A-Za-z0-9_.-]+|\"[^\"]+\"|'[^']+'):(?: +(.*))?$", raw)
        if not match:
            raise ValueError(f"line {number}: not a simple 'key: value' line: {raw.strip()[:60]}")
        key, value = match.group(2).strip("\"'"), (match.group(3) or "").strip()
        if last and indent > last[0]:
            child: dict = {}
            last[1][last[2]] = child
            stack.append((last[0], child))
        while indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        parent[key] = value
        last = None
        if not value or value.startswith("#"):
            last = (indent, parent, key)
        elif value[0] in "|>":
            block = indent
    return root


def _is_plural(value: object) -> bool:
    return isinstance(value, dict) and bool(value) and set(value) <= PLURAL_FORMS


def count_keys(english: dict, other: dict, plurals: bool = False) -> tuple[int, list[str]]:
    """How many English keys there are, and which of them the other language lacks.

    Nested objects count per leaf, named with dots (`config.step.user.title`). A key counts
    as translated when it is there at all, even with the English text. With `plurals`, an
    English plural object is done in full once the language has that key: languages use
    different plural forms, so a language with only `other` is not missing `one`.
    """
    total = 0
    missing: list[str] = []

    def walk(en: dict, tr: object, prefix: str) -> None:
        nonlocal total
        have = tr if isinstance(tr, dict) else {}
        for key, value in en.items():
            name = f"{prefix}{key}"
            if not isinstance(value, dict):
                total += 1
                if key not in have:
                    missing.append(name)
            elif plurals and _is_plural(value):
                total += len(value)
                if key not in have:
                    missing.extend(f"{name}.{form}" for form in value)
            else:
                walk(value, have.get(key), name + ".")

    walk(english, other, "")
    return total, missing


def machine_keys(root: Path, sub: str, code: str) -> list[str]:
    """The language's record of machine-filled keys for one set; empty when there is none."""
    path = root / MACHINE_RECORDS / sub / f"{code}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [key for key in data if isinstance(key, str)] if isinstance(data, list) else []


def count_machine(english: dict, other: dict, keys: list[str], plurals: bool = False) -> int:
    """How many of the translated keys are in the machine record, counted the way count_keys counts.

    Record keys are named with dots. With `plurals` the files are flat (a sidebar key has dots
    in its own name) and a plural object counts once for each English form.
    """
    count = 0
    for key in set(keys):
        en: object = english
        tr: object = other
        for part in [key] if plurals else key.split("."):
            en = en.get(part) if isinstance(en, dict) else None
            tr = tr.get(part) if isinstance(tr, dict) else None
        if en is None or tr is None:
            continue
        if plurals and _is_plural(en):
            count += len(en)
        elif not isinstance(en, dict):
            count += 1
    return count


def percent(done: int, total: int) -> int:
    """A whole percentage, rounded down so 100 means nothing is missing."""
    return done * 100 // total if total else 100


def _language_file(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    data = json.loads(text) if path.suffix == ".json" else options_yaml(text)
    return data if isinstance(data, dict) else {}


def translation_progress(root: Path = ROOT) -> list[dict]:
    """One entry per language other than English, the most complete first."""
    english = [_language_file(root / folder / f"en{suffix}") for _, folder, suffix, _ in TRANSLATION_AREAS]
    codes = {
        p.stem
        for _, folder, suffix, _ in TRANSLATION_AREAS
        for p in (root / folder).glob(f"*{suffix}")
        if p.stem != "en"
    }
    languages = []
    for code in codes:
        areas = []
        name = code
        for (label, folder, suffix, plurals), source, sub in zip(
            TRANSLATION_AREAS, english, MACHINE_FOLDERS, strict=True
        ):
            path = root / folder / f"{code}{suffix}"
            data = _language_file(path) if path.exists() else {}
            if folder.endswith("i18n") and isinstance(data.get("language.name"), str):
                name = data["language.name"] or code
            total, missing = count_keys(source, data, plurals)
            areas.append(
                {
                    "label": label,
                    "file": f"{folder}/{code}{suffix}",
                    "exists": path.exists(),
                    "total": total,
                    "done": total - len(missing),
                    "missing": missing,
                    "machine": count_machine(source, data, machine_keys(root, sub, code), plurals),
                }
            )
        languages.append(
            {
                "code": code,
                "name": name,
                "areas": areas,
                "total": sum(a["total"] for a in areas),
                "done": sum(a["done"] for a in areas),
                "machine": sum(a["machine"] for a in areas),
            }
        )
    return sorted(languages, key=lambda lang: (-lang["done"] / (lang["total"] or 1), lang["name"].lower()))


def _progress(label: str, done: int, total: int, strong: bool = False, machine: int = 0) -> str:
    """One bar. With machine-filled keys it has two parts: checked (solid) and to review (striped)."""
    share = percent(done, total)
    if machine and total:
        checked = done - machine
        solid, striped = checked * 100 / total, machine * 100 / total
        said = f"{html.escape(label)}: {share}% translated, {machine:,} of {done:,} filled by machine and to review"
        return (
            f'<div class="tr-row{" overall" if strong else ""}"><span class="tr-label">{html.escape(label)}</span>'
            f'<div class="tr-bar" role="img" aria-label="{said}">'
            f'<span class="tr-solid" style="width:{solid:.2f}%"></span>'
            f'<span class="tr-machine" style="width:{striped:.2f}%"></span></div>'
            f'<span class="tr-num"><b>{share}%</b> <span class="muted">{done:,} of {total:,}</span></span>'
            f'<span class="tr-split muted">{checked:,} checked · {machine:,} by machine, to review</span></div>'
        )
    return (
        f'<div class="tr-row{" overall" if strong else ""}"><span class="tr-label">{html.escape(label)}</span>'
        f'<progress max="{total or 1}" value="{done if total else 1}" aria-label="{html.escape(label)}: {share}% translated">{share}%</progress>'
        f'<span class="tr-num"><b>{share}%</b> <span class="muted">{done:,} of {total:,}</span></span></div>'
    )


def language_card(lang: dict) -> str:
    code, name = html.escape(lang["code"]), html.escape(lang["name"])
    rows = _progress("Overall", lang["done"], lang["total"], strong=True, machine=lang.get("machine", 0))
    lists = []
    for area in lang["areas"]:
        rows += _progress(area["label"], area["done"], area["total"], machine=area.get("machine", 0))
        missing = area["missing"]
        if not missing:
            continue
        shown = "".join(f"<li><code>{html.escape(key)}</code></li>" for key in missing[:MISSING_SHOWN])
        more = len(missing) - MISSING_SHOWN
        rest = f'<p class="muted">and {more:,} more.</p>' if more > 0 else ""
        file = (
            f'<a href="{REPO_URL}/blob/main/{html.escape(area["file"])}" rel="noopener"><code>{html.escape(area["file"])}</code></a>'
            if area["exists"]
            else f"<code>{html.escape(area['file'])}</code> (no file yet)"
        )
        lists.append(
            f"<h4>{html.escape(area['label'])}: {len(missing):,} missing</h4>"
            f'<p class="muted">{file}</p><ul class="keys">{shown}</ul>{rest}'
        )
    left = lang["total"] - lang["done"]
    details = (
        f"<details><summary>{left:,} missing key{'s' if left != 1 else ''}</summary>{''.join(lists)}</details>"
        if lists
        else '<p class="votes">Nothing missing.</p>'
    )
    return f"""<article class="lang" id="lang-{code}">
  <header><h3 lang="{code}">{name}</h3><span class="badge early">{code}</span></header>
  {rows}
  {details}
</article>"""


def translations_page(languages: list[dict], nav: list) -> str:
    cards = "".join(language_card(lang) for lang in languages)
    keys = languages[0]["total"] if languages else 0
    body = f"""<h1>{TRANSLATIONS_TITLE}</h1>
<p class="lede">How much of Shepherd is translated into each of its {len(languages)} languages, out of {keys:,} English keys. Text with no translation shows in English.</p>
<div class="cta">
  <p><strong>Want to help?</strong> Open the list under a language to see which keys are missing, add them to that language's files and open a pull request. Fixes to existing text and new languages are welcome too. <a href="{TRANSLATE_URL}" rel="noopener">How to translate Shepherd</a> has the steps.</p>
</div>
<p class="tr-legend"><span><i class="tr-solid"></i>Translated by a person, or checked</span><span><i class="tr-machine"></i>Filled by machine, to review</span></p>
<p><strong>How to review.</strong> Striped text was translated by machine so nothing shows in English, and it may read oddly. If you speak the language, read it in the app, fix what is wrong in the language file and mark the keys you checked. <a href="{REVIEW_URL}" rel="noopener">Reviewing a machine translation</a> has the steps.</p>
<div class="langs">{cards}</div>
<h2 id="about"><a class="anchor" href="#about">About the numbers</a></h2>
<ul>
<li>A key counts as translated when the language file has it. A value that is the same as the English one still counts, because many are meant to be the same (names, units, short labels). So a file copied from English shows as 100%.</li>
<li><strong>Sidebar and cards</strong> is the app's sidebar and the dashboard cards, <strong>App options</strong> is the app's Configuration tab in Home Assistant, and <strong>Integration</strong> is its setup, options, actions and entity names. Overall is all keys together, so the sidebar counts most.</li>
<li>Nested keys are counted one by one and named with dots. A plural text counts once for each English form (<code>one</code>, <code>other</code>); a language that has the key is counted in full, whichever plural forms it uses.</li>
<li>A key filled by machine counts as translated. It stays striped until someone marks it as checked, even when its text has been edited.</li>
<li>Percentages are rounded down, so 100% means nothing is missing. Each list shows the first {MISSING_SHOWN} missing keys, in the order of the English file.</li>
<li>The page is made from the language files in the repository each time this site is rebuilt.</li>
</ul>
"""
    return page(
        TRANSLATIONS_TITLE,
        body,
        "translations.html",
        nav,
        description="How much of Shepherd is translated into each language, and which keys are missing.",
    )


# ------------------------------------------------------------------ build


def build(out: Path, offline: bool = False) -> list[str]:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    nav = sidebar()
    using = next((links for name, links in nav if name == "Using it"), None)
    if using is None:
        nav.append(("Ratings", []))
        using = nav[-1][1]
    using.append((RATINGS_TITLE, "ratings.html"))
    helping = next((links for name, links in nav if name == "Help"), None)
    if helping is None:
        nav.append(("Help", []))
        helping = nav[-1][1]
    helping.append((TRANSLATIONS_TITLE, "translations.html"))
    written = []
    for source in sorted(GUIDE.glob("*.md")):
        if source.name.startswith("_"):
            continue
        title, body, toc = markdown(source.read_text(encoding="utf-8"))
        name = slug(source.stem)
        (out / name).write_text(page(title or source.stem, body, name, nav, toc), encoding="utf-8")
        written.append(name)
    data = json.loads(RATINGS.read_text(encoding="utf-8"))
    info = device_info(data.get("models") or {}, offline=offline)
    (out / "ratings.html").write_text(ratings_page(data, nav, info), encoding="utf-8")
    written.append("ratings.html")
    (out / "translations.html").write_text(translations_page(translation_progress(), nav), encoding="utf-8")
    written.append("translations.html")
    for asset in ASSETS.iterdir():
        if asset.is_file() and asset.suffix != ".json":
            shutil.copy2(asset, out / asset.name)
    shutil.copy2(ROOT / "custom_components" / "z2m_tracker" / "brand" / "icon.png", out / "icon.png")
    shutil.copytree(FONTS, out / "fonts")
    shutil.copytree(IMAGES, out / "images")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return written


def main(argv: list[str]) -> int:
    offline = "--offline" in argv
    args = [a for a in argv[1:] if a != "--offline"]
    out = Path(args[0]) if args else ROOT / "_site"
    written = build(out, offline=offline)
    print(f"Built {len(written)} pages in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
