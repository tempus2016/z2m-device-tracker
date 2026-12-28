"""Community firmware reports: the report, its check, the counts, the lookups, the script, the routes and the page."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import community
import firmware_reports
import pytest
from community import CommunityRatings, model_key, parse_issue, parse_report
from conftest import PLUG, SENSOR, coordinator, send, z2m_device
from firmware_reports import FAULTS, aggregate, build, last_updates, result, validate
from test_community import gh_issue, issue_body, script
from test_community import report as rating_report
from test_model_advice import BAD, needs_node, run_page

ROOT = Path(__file__).resolve().parent.parent
RECORD = {"ieee": SENSOR, "vendor": "FakeCo", "model": "FK-1", "friendly_name": "Sim Secret Room", "area": "Attic"}
UPDATE = {"version": "33", "build": "2.1.4"}


def text_of(outcome: str = "worked", faults=(), version: str = "33", **record) -> str:
    choice = {"outcome": outcome, "faults": list(faults)}
    return build({**RECORD, **record}, {"version": version, "build": "2.1.4"}, choice)["text"]


def counted(*reports: tuple) -> dict:
    items = []
    for text in reports:
        clean, errors = validate(parse_report(text))
        assert errors == []
        items.append(clean)
    return aggregate(items)


# ------------------------------------------------------------------ the report


def test_a_report_holds_the_model_the_version_and_the_choices_only():
    made = build(
        RECORD, UPDATE, {"outcome": "broke", "faults": ["lost_feature", "drops_off", "my dog"], "comment": "hi"}
    )
    assert made["problems"] == []
    assert made["text"].splitlines() == [
        "schema: 1",
        "type: firmware",
        "vendor: FakeCo",
        "model: FK-1",
        "version: 33",
        "build: 2.1.4",
        "outcome: broke",
        "faults: drops_off, lost_feature",
    ]
    query = parse_qs(urlparse(made["url"]).query)
    # What the link sends is what the page shows: the title, the report and the form's name.
    assert query == {"template": [community.TEMPLATE], "title": [made["title"]], "report": [made["text"]]}
    assert made["title"] == "Firmware: FakeCo FK-1 33 (broke)"
    for private in ("Sim Secret", "Attic", SENSOR, "my dog", "hi:"):
        assert private not in made["url"]


def test_missing_choices_are_named():
    assert build(RECORD, UPDATE, {})["problems"] == ["outcome"]
    assert build(RECORD, UPDATE, {"outcome": "great", "faults": "x"})["problems"] == ["outcome"]
    assert build(RECORD, UPDATE, {"outcome": "broke"})["problems"] == ["faults"]
    worked = build(RECORD, UPDATE, {"outcome": "worked", "faults": ["drops_off"]})
    assert worked["problems"] == [] and "faults" not in worked["text"]


def test_a_report_survives_the_issue_form():
    body = issue_body(text_of("broke", ["battery_drain"]))
    clean, errors = validate(parse_report(parse_issue(body)["report"]))
    assert errors == [] and clean["faults"] == ["battery_drain"] and clean["build"] == "2.1.4"


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("schema: 1", "schema: 2", "schema"),
        ("vendor: FakeCo", "vendor: ---", "vendor"),
        ("model: FK-1", "", "model"),
        ("version: 33", "version: <script>", "version"),
        ("version: 33", "version: [x](https://example.invalid)", "version"),
        ("version: 33", "version: " + "9" * 41, "version"),
        ("outcome: broke", "outcome: fine", "outcome"),
        ("faults: drops_off", "faults: drops_off, @someone", "faults"),
        ("faults: drops_off", "", "faults"),
        ("outcome: broke", "outcome: worked", "faults"),
    ],
)
def test_validate_refuses_what_the_app_never_writes(old, new, problem):
    clean, errors = validate(parse_report(text_of("broke", ["drops_off"]).replace(old, new)))
    assert clean is None and any(problem in e for e in errors)


def test_an_odd_build_is_dropped_not_shown():
    clean, _ = validate(parse_report(text_of().replace("build: 2.1.4", "build: <b>")))
    assert clean["build"] is None


def test_last_updates_takes_the_newest_that_succeeded():
    def entry(ieee, to, ok=True, **extra):
        return {"ieee": ieee, "to": to, "result": "ok" if ok else "failed", **extra}

    history = [entry("a", 1), entry("a", 2, to_build="1.2"), entry("a", 3, ok=False), entry("b", None), entry("c", -1)]
    assert last_updates(history) == {"a": {"version": "2", "build": "1.2"}}
    assert last_updates(None) == last_updates([None, "x"]) == {}


# ------------------------------------------------------------------ counting and reading


def test_counts_per_version():
    firmware = counted(text_of(), text_of(), text_of("broke", ["drops_off"]), text_of(version="9"))
    versions = firmware[model_key("FakeCo", "FK-1")]["versions"]
    assert list(versions) == ["33", "9"]
    assert versions["33"] == {
        "build": "2.1.4",
        "worked": 2,
        "broke": 1,
        "faults": {"drops_off": 1},
        "latest": None,
    }


def test_result_needs_the_maker_the_model_and_the_version():
    data = {"firmware": counted(text_of())}
    assert result(data, RECORD, 33)["worked"] == 1
    assert result(data, RECORD, 34) is None and result(data, RECORD, None) is None
    assert result(data, {**RECORD, "vendor": "Other"}, 33) is None
    assert result({}, RECORD, 33) is None


def test_a_broken_file_is_never_shown():
    key = model_key("FakeCo", "FK-1")
    good = {"build": BAD, "worked": 1, "broke": 0, "faults": {BAD: 3, "drops_off": BAD, "lost_feature": 1}}
    for versions in (None, [], {"33": None}, {"33": {**good, "worked": BAD}}, {"33": {**good, "worked": 0}}):
        assert result({"firmware": {key: {"versions": versions}}}, RECORD, 33) is None
    said = result({"firmware": {key: {"versions": {"33": good, BAD: good}}}}, RECORD, 33)
    assert said == {"version": "33", "build": None, "worked": 1, "broke": 0, "faults": {"lost_feature": 1}}


# ------------------------------------------------------------------ the script


def fw_issue(number, text, **kw):
    return gh_issue(number, issue_body(text, kw.pop("comment", "")), **kw)


def test_check_takes_a_firmware_report(tmp_path):
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"issue": fw_issue(1, text_of(model="F`K @x"))}), encoding="utf-8")
    answer = script.check(str(event))
    assert answer["valid"] is True and "firmware `33` for the `FakeCo F'K @x`" in answer["message"]
    event.write_text(json.dumps({"issue": fw_issue(1, text_of("broke"))}), encoding="utf-8")
    answer = script.check(str(event))
    assert answer["valid"] is False and "faults is missing" in answer["message"]


def test_collect_firmware_counts_one_per_account_and_version():
    issues = [
        fw_issue(1, text_of(), created="2026-11-01T00:00:00Z"),
        fw_issue(2, text_of("broke", ["drops_off"]), created="2026-11-05T00:00:00Z", comment="Call me"),
        fw_issue(3, text_of(version="34")),
        fw_issue(4, text_of(), user="bob"),
        fw_issue(5, text_of(), user="eve", labels=("rating", "rating-rejected")),
        fw_issue(6, text_of(), user="new"),
        fw_issue(7, "type: firmware", user="carol"),
        fw_issue(8, community.report_text(list(rating_report().items()))),
    ]
    reports = script.collect_firmware(issues)
    assert [r["issue"] for r in reports] == [3, 4, 6, 2]
    assert all("comment" not in r and "reporter" not in r for r in reports)
    accounts = {"alice": "2020-01-01T00:00:00Z", "bob": "2020-01-01T00:00:00Z", "new": "2026-11-20T00:00:00Z"}
    assert [r["issue"] for r in script.collect_firmware(issues, accounts, "2026-11-30")] == [3, 4, 2]
    # Ratings are counted as before: a firmware report is neither one nor a skipped issue.
    ratings, skipped = script.collect(issues)
    assert [r["issue"] for r in ratings] == [8] and skipped == 2


def test_build_writes_the_counts_next_to_the_ratings(tmp_path, monkeypatch, capsys):
    target, notes, issues = tmp_path / "ratings.json", tmp_path / "changes.md", tmp_path / "issues.json"
    monkeypatch.setattr(script, "TARGET", target)
    monkeypatch.setenv("RATINGS_CHANGES", str(notes))
    issues.write_text(json.dumps([fw_issue(4, text_of())]), encoding="utf-8")
    assert script.build([str(issues)]) == 0
    data = json.loads(target.read_text(encoding="utf-8"))
    assert community._valid_file(data) and data["models"] == {}
    assert result(data, RECORD, 33)["worked"] == 1
    assert "- `FakeCo FK-1` `33`: worked for 1, broke something for 0. Issues: #4" in notes.read_text(encoding="utf-8")
    capsys.readouterr()
    assert script.build([str(issues)]) == 0
    assert "no change" in capsys.readouterr().out
    assert "Firmware reports" not in notes.read_text(encoding="utf-8")


def test_a_file_without_reports_looks_as_it_always_did():
    assert "firmware" not in community.ratings_file({}, "2026-11-01T00:00:00Z", {})


def test_site_lists_the_counts_and_escapes_them():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import build_site

    firmware = counted(text_of("broke", ["drops_off"], vendor=BAD))
    html = build_site.firmware_section({"firmware": firmware})
    assert "Drops off the network (1)" in html and "33 (2.1.4)" in html and "<img" not in html
    assert build_site.firmware_section({"models": {}}) == ""


# ------------------------------------------------------------------ in the app


@pytest.fixture
def home(tracker, tmp_path):
    bundled = tmp_path / "bundled.json"
    firmware = counted(text_of(), text_of("broke", ["drops_off"]))
    bundled.write_text(json.dumps(community.ratings_file({}, "2026-11-01T00:00:00Z", firmware)), encoding="utf-8")
    tracker.community = CommunityRatings(bundled, tmp_path / "cache.json", tmp_path / "id")
    send(tracker, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Sim Door"), z2m_device(PLUG, "Sim Plug")])
    send(tracker, "Sim Door", {"update": {"state": "available", "installed_version": 32, "latest_version": 33}})
    tracker.data["ota_history"] = [{"ieee": PLUG, "from": 32, "to": 33, "to_build": "2.1.4", "result": "ok"}]
    return tracker


def test_the_page_gets_what_others_said(home):
    firmware = json.loads(home.snapshot_json())["community"]["firmware"]
    assert firmware["offered"][SENSOR]["worked"] == firmware["offered"][SENSOR]["broke"] == 1
    assert firmware["installed"][PLUG]["version"] == "33" and firmware["installed"][PLUG]["said"]["worked"] == 1
    assert set(firmware["offered"]) == {SENSOR} and set(firmware["installed"]) == {PLUG}


def test_route_uses_the_recorded_version_only(home, monkeypatch):
    import main  # noqa: F401 - the route modules read the state main builds, so main loads first
    import routes_devices
    from demo import refuses_post
    from routes import POST_ROUTES

    monkeypatch.setattr(routes_devices, "tracker", home)
    post = POST_ROUTES["/api/community/firmware"]
    status, made = post({"choice": {"outcome": "worked", "version": "99"}, "version": "99"}, PLUG)
    assert status == 200 and "version: 33" in made["text"] and "99" not in made["url"]
    assert post({"choice": "x"}, PLUG)[1]["problems"] == ["outcome"]
    assert post({}, SENSOR)[0] == post({}, "0xf00dcafe0000ffff")[0] == post({}, "")[0] == 404
    assert refuses_post("/api/community/firmware")


@needs_node
def test_what_the_page_writes():
    calls = f"""
    const d = (ieee) => ({{ ieee, vendor: "FakeCo", model: "FK-1" }});
    for (const i of ["a", "b", "c"]) state.byIeee.set(i, d(i));
    const said = {{ version: "33", build: null, worked: 12, broke: 2, faults: {{ drops_off: 2, "{BAD}": 1 }} }};
    state.data.community.firmware = {{ offered: {{ a: said }}, installed: {{ a: {{ version: "33", build: "2.1.4", said: null }}, b: {{ version: "33", build: null, said }} }} }};
    const history = [{{ ieee: "a", to: 33, result: "ok" }}, {{ ieee: "b", to: 33, result: "ok" }}, {{ ieee: "a", to: 32, result: "ok" }}, {{ ieee: "c", to: 33, result: "ok" }}];
    const list = [...fwReportable(history)].map((h) => history.indexOf(h));
    console.log(JSON.stringify([text(fwSaid(fwOffered(d("a")))), fwSaid(fwOffered(d("c"))), text(fwCommunity(d("a"))), fwCommunity(d("c")), list]));"""
    assert run_page(calls) == [
        "Others: worked for 12, broke something for 2 · Drops off the network (2)",
        "",
        "Last update: firmware 33 (2.1.4) Nobody has reported on this update yet. How did it go?",
        "",
        [0],
    ]


def test_page_and_app_name_the_same_faults():
    js = ROOT / "z2m_tracker" / "app" / "www" / "js"
    assert f"const FW_FAULTS = {json.dumps(list(FAULTS))};" in (js / "upkeep.js").read_text(encoding="utf-8")
    texts = json.loads((js.parent / "i18n" / "en.json").read_text(encoding="utf-8"))
    assert all(f"fwreport.fault.{f}" in texts for f in FAULTS)
    assert all(f"fwreport.{o}" in texts for o in firmware_reports.OUTCOMES)
