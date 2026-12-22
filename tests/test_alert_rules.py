"""Settings → "How alerts work right now": the sentences built from the alert settings.

The builder lives in www/js/rules.js as a plain function of what api/settings returns, with no page
behind it, so node can load the file and run it against the English strings. Those tests are skipped
where node is not installed.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "z2m_tracker" / "app" / "www"
RULES = WWW / "js" / "rules.js"
ENGLISH = WWW / "i18n" / "en.json"
SETTINGS_JS = (WWW / "js" / "settings.js").read_text(encoding="utf-8")
PAGE = (WWW / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")

needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")

CHECKS = [
    {"key": "offline", "label": "Offline", "event": False},
    {"key": "battery_low", "label": "Low battery", "event": False},
    {"key": "network_offline", "label": "Network offline", "event": False},
    {"key": "weak_signal", "label": "Weak signal", "event": False},
    {"key": "update", "label": "Firmware update available", "event": False},
    {"key": "chatty", "label": "Chatty", "event": False},
    {"key": "joined", "label": "Device joined", "event": True},
    {"key": "left", "label": "Device left", "event": True},
]

# The page's own translate function, cut down: English plurals and {name} filling. A key that is
# missing from en.json fails the test instead of printing itself.
SCRIPT = """
const { alertRules } = require(process.argv[1]);
const en = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
const plurals = new Intl.PluralRules("en");
const t = (key, vars) => {
  if (!Object.hasOwn(en, key)) throw new Error("missing key " + key);
  const v = en[key];
  const s = v && typeof v === "object" ? v[plurals.select(Number(vars?.n ?? 0))] ?? v.other : String(v);
  return vars ? s.replace(/\\{(\\w+)\\}/g, (m, k) => (Object.hasOwn(vars, k) ? String(vars[k] ?? "") : m)) : s;
};
console.log(JSON.stringify(alertRules(JSON.parse(process.argv[3]), t)));
"""


def payload(settings: dict | None = None, **extra) -> dict:
    """What api/settings sends, with invented values, plus the two facts the page adds."""
    base = {
        "alerts_enabled": True,
        "persistent_notifications": False,
        "fire_events": True,
        "notify_service": "notify.mobile_app_sim_phone",
        "offline_alert_minutes": 60,
        "critical_offline_minutes": 5,
        "alert_repeat_hours": 24,
        "battery_alert_percent": 15,
        "notify_checks": ["offline", "battery_low", "network_offline", "weak_signal", "joined"],
        "disabled_checks": ["chatty"],
        "quiet_hours": False,
        "quiet_start": "22:00",
        "quiet_end": "07:00",
        "escalate_enabled": False,
        "escalate_hours": 2,
        "escalate_service": "",
        "escalate_critical_only": True,
        "expected_outages": True,
        "weekly_summary": True,
        "summary_day": 0,
        "summary_hour": 9,
        "daily_summary": False,
    }
    base.update(settings or {})
    place = {"enabled": False, "ready": False, "last": None}
    out = {
        "settings": base,
        "outbound": {
            "webhook": {**place, "url": "", "secret_saved": False},
            "ntfy": {**place, "url": "", "topic": "", "token_saved": False},
            "telegram": {**place, "chat_id": "", "token_saved": False},
        },
        "checks": CHECKS,
        "muted": [],
        "home_assistant": True,
        "critical": 0,
        "paused": None,
    }
    out.update(extra)
    return out


def build(data: dict) -> dict:
    done = subprocess.run(
        [NODE, "-e", SCRIPT, str(RULES), str(ENGLISH), json.dumps(data)],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    return json.loads(done.stdout)


def line(result: dict, line_id: str) -> dict:
    return next(x for x in result["lines"] if x["id"] == line_id)


def warn_ids(result: dict) -> list[str]:
    return [w["id"] for w in result["warns"]]


@needs_node
def test_defaults_read_as_a_few_plain_sentences():
    result = build(payload())
    assert [x["id"] for x in result["lines"]] == ["offline", "battery", "checks", "summary", "now"]
    assert line(result, "offline")["text"] == (
        "Every device: a message after 1 hour offline, at any time of day, to notify.mobile_app_sim_phone."
    )
    assert line(result, "battery")["text"] == (
        "Batteries at 15 % or below: one message, not again for 24 hours after it clears, "
        "at any time of day, to notify.mobile_app_sim_phone."
    )
    assert line(result, "summary")["text"] == "Summary: weekly on Monday at 09:00. No daily summary."
    assert line(result, "now")["text"] == "Muted now: nothing. Paused: no."
    assert result["warns"] == [] and result["off"] is False


@needs_node
def test_critical_devices_get_their_own_sentence_with_quiet_hours_and_escalation():
    result = build(
        payload(
            {
                "quiet_hours": True,
                "escalate_enabled": True,
                "escalate_service": "notify.mobile_app_sim_partner",
                "escalate_hours": 1,
            },
            critical=4,
        )
    )
    assert [x["id"] for x in result["lines"]][:2] == ["critical", "offline"]
    assert line(result, "critical")["text"] == (
        "4 critical devices: a message after 5 minutes offline, also during quiet hours, "
        "to notify.mobile_app_sim_phone, then to notify.mobile_app_sim_partner if nobody answers in 1 hour."
    )
    # Escalation is for critical devices only, so the others' sentence has no "then to".
    assert line(result, "offline")["text"] == (
        "Every other device: a message after 1 hour offline, held between 22:00 and 07:00 and summed up at 07:00, "
        "to notify.mobile_app_sim_phone."
    )
    assert result["warns"] == []
    everyone = build(
        payload(
            {"escalate_enabled": True, "escalate_service": "notify.sim_partner", "escalate_critical_only": False},
            critical=1,
        )
    )
    assert line(everyone, "critical")["text"].startswith("1 critical device: ")
    assert line(everyone, "offline")["text"].endswith("then to notify.sim_partner if nobody answers in 2 hours.")


@needs_node
def test_every_place_a_message_goes_is_named_but_never_a_secret():
    data = payload({"persistent_notifications": True})
    data["outbound"]["ntfy"].update(enabled=True, ready=True, url="https://ntfy.example", topic="sim-secret-topic")
    data["outbound"]["telegram"].update(enabled=True, ready=True, chat_id="123456", token_saved=True)
    data["outbound"]["webhook"].update(enabled=True, ready=True, url="https://hooks.example/…", secret_saved=True)
    result = build(data)
    assert line(result, "offline")["text"].endswith(
        "to notify.mobile_app_sim_phone, ntfy, Telegram, webhook (https://hooks.example/…), "
        "and a Home Assistant notification."
    )
    everything = json.dumps(result)
    assert "sim-secret-topic" not in everything and "123456" not in everything


@needs_node
def test_delay_wording():
    def text(minutes):
        return line(build(payload({"offline_alert_minutes": minutes})), "offline")["text"]

    assert "a message as soon as it is offline," in text(0)
    assert "a message after 1 minute offline," in text(1)
    assert "a message after 90 minutes offline," in text(90)
    assert "a message after 2 hours offline," in text(120)


@needs_node
def test_checks_are_counted_and_listed_the_way_settings_shows_them():
    checks = line(build(payload()), "checks")
    # Offline and Low battery have their own sentences. An event check that does not notify is off.
    assert checks["text"] == (
        "3 more checks send a message the same way. Shown in Shepherd only, no message: 1 check. "
        "Switched off: 2 checks."
    )
    assert checks["groups"] == [
        {"label": "Sends a message (3)", "items": ["Network offline", "Weak signal", "Device joined"]},
        {"label": "Shown in Shepherd only (1)", "items": ["Firmware update available"]},
        {"label": "Switched off (2)", "items": ["Chatty", "Device left"]},
        {"label": "A network that goes offline at its usual time sends no message.", "items": []},
    ]
    without = line(build(payload({"expected_outages": False})), "checks")
    assert len(without["groups"]) == 3


@needs_node
def test_a_check_that_only_shows_says_so():
    result = build(payload({"notify_checks": ["network_offline"], "disabled_checks": ["battery_low"]}, critical=2))
    assert line(result, "offline")["text"] == "Offline devices show in Shepherd only: no message."
    assert line(result, "battery")["text"] == "The Low battery check is off."
    assert line(result, "critical")["text"] == (
        "2 critical devices: no message when one goes offline, because the Offline check does not notify."
    )
    assert warn_ids(result) == ["critical_silent"]
    repeat = line(build(payload({"alert_repeat_hours": 0})), "battery")["text"]
    assert "again each time the level drops back" in repeat


@needs_node
def test_alerts_off_is_one_sentence_and_one_warning():
    result = build(payload({"alerts_enabled": False}, muted=[{"ieee": "0xf00dcafe00000001", "kind": "offline"}]))
    assert result["off"] is True
    assert [x["id"] for x in result["lines"]] == ["off", "now"]
    assert line(result, "off")["text"].startswith("Send alerts is off: no alert and no summary message is sent.")
    assert result["warns"] == [
        {
            "id": "off_but_notify",
            "text": "5 checks are set to notify, but Send alerts is off, so they send nothing.",
            "to": '[data-set="alerts_enabled"]',
        }
    ]
    quiet = build(payload({"alerts_enabled": False, "notify_checks": []}))
    assert quiet["warns"] == []


@needs_node
def test_nowhere_to_send_is_warned_about():
    assert warn_ids(build(payload({"notify_service": ""}))) == ["event_only"]
    nowhere = build(payload({"notify_service": "", "fire_events": False}))
    assert warn_ids(nowhere) == ["nowhere"]
    assert line(nowhere, "offline")["text"].endswith("but there is nowhere to send it.")
    inside = build(payload({"notify_service": "", "persistent_notifications": True}))
    assert warn_ids(inside) == ["ha_only"]
    # Another place that is set up is somewhere to send it.
    data = payload({"notify_service": ""})
    data["outbound"]["ntfy"].update(enabled=True, ready=True)
    assert warn_ids(build(data)) == []
    data["outbound"]["ntfy"].update(ready=False)
    assert warn_ids(build(data)) == ["place_not_ready", "event_only"]
    assert warn_ids(build(payload(home_assistant=False))) == ["no_ha"]


@needs_node
def test_quiet_hours_that_do_nothing_or_too_much_are_warned_about():
    same = build(payload({"quiet_hours": True, "quiet_start": "07:00", "quiet_end": "07:00"}))
    assert warn_ids(same) == ["quiet_same"]
    # The app holds nothing then, and the sentence says the same.
    assert "at any time of day" in line(same, "offline")["text"]
    long = build(payload({"quiet_hours": True, "quiet_start": "08:00", "quiet_end": "07:00"}))
    assert [w["text"] for w in long["warns"]] == [
        "Quiet hours cover 23 hours of the day. Most alerts will only arrive in the summary at 07:00."
    ]
    assert warn_ids(build(payload({"quiet_hours": True}))) == []


@needs_node
def test_escalation_that_cannot_work_is_warned_about():
    on = {"escalate_enabled": True}
    assert warn_ids(build(payload(on, critical=1))) == ["escalate_no_service"]
    same = {**on, "escalate_service": "notify.mobile_app_sim_phone"}
    assert warn_ids(build(payload(same, critical=1))) == ["escalate_same"]
    other = {**on, "escalate_service": "notify.sim_partner"}
    assert warn_ids(build(payload(other, critical=0))) == ["escalate_no_critical"]
    assert warn_ids(build(payload({**other, "escalate_critical_only": False}, critical=0))) == []
    # Not known yet (the device list has not loaded): no guess, no warning.
    assert warn_ids(build(payload(other, critical=None))) == []


@needs_node
def test_a_critical_delay_that_is_not_shorter_is_warned_about():
    result = build(payload({"critical_offline_minutes": 60}, critical=1))
    assert warn_ids(result) == ["critical_not_sooner"]


@needs_node
def test_mutes_and_a_pause_show_in_the_last_sentence():
    muted = [
        {"ieee": "0xf00dcafe00000001", "kind": "offline"},
        {"ieee": "0xf00dcafe00000001", "kind": "battery_low"},
        {"ieee": "0xf00dcafe00000002", "kind": "offline"},
    ]
    result = build(payload(muted=muted, paused={"since": "2026-12-20T10:00:00+00:00", "until": None, "pending": 2}))
    assert line(result, "now")["text"] == (
        "Muted now: 2 devices. Paused: yes, until you resume. 2 problems are waiting."
    )
    timed = build(payload(paused={"since": "2026-12-20T10:00:00+00:00", "until": "2026-12-20T11:00:00+00:00"}))
    assert line(timed, "now")["text"] == "Muted now: nothing. Paused: yes, until 2026-12-20T11:00:00+00:00."


@needs_node
def test_ignored_ghost_routers_on_one_network_count_one_each():
    ghost = {"ieee": "network:zigbee2mqtt", "kind": "ghost_router", "until": None}
    muted = [
        {"ieee": "0xf00dcafe00000001", "kind": "offline"},
        {"ieee": "0xf00dcafe00000001", "kind": "battery_low"},
        {**ghost, "key": "ghost_router:zigbee2mqtt:0xf00dcafe000000aa"},
        {**ghost, "key": "ghost_router:zigbee2mqtt:0xf00dcafe000000ab"},
    ]
    assert line(build(payload(muted=muted)), "now")["text"].startswith("Muted now: 3 devices.")


@needs_node
def test_summaries():
    def text(**settings):
        return line(build(payload(settings)), "summary")["text"]

    assert text(weekly_summary=False) == "No weekly or daily summary."
    assert text(weekly_summary=False, daily_summary=True, summary_hour=7) == (
        "Summary: daily at 07:00 when there is something to report. No weekly summary."
    )
    assert text(daily_summary=True, summary_day=6) == (
        "Summaries: weekly on Sunday at 09:00, and daily at 09:00 when there is something to report."
    )


@needs_node
def test_every_edit_link_points_at_a_control_settings_draws():
    script = "console.log(JSON.stringify(require(process.argv[1]).RULE_TO));"
    done = subprocess.run([NODE, "-e", script, str(RULES)], capture_output=True, text=True, timeout=30, check=True)
    for name, selector in json.loads(done.stdout).items():
        if selector.startswith("#"):
            assert f'id="{selector[1:]}"' in SETTINGS_JS, name
            continue
        attr, value = selector.strip("[]").split("=")
        value = value.strip('"')
        if attr in ("data-section", "data-set"):
            drawn = f'{attr}="{value}"' in SETTINGS_JS or f'sw("{value}"' in SETTINGS_JS
        elif attr == "data-num":
            drawn = f'num("{value}"' in SETTINGS_JS
        else:
            drawn = attr == "data-checksel" and 'data-checksel="${c.key}"' in SETTINGS_JS
        assert drawn, name
    # Every line and warning uses one of those, and nothing else.
    result = build(payload({"quiet_hours": True, "escalate_enabled": True}, critical=1))
    targets = [e["to"] for x in result["lines"] for e in x["edits"]] + [w["to"] for w in result["warns"]]
    assert targets and all(isinstance(x, str) and x for x in targets)


def test_the_page_loads_the_builder_before_settings_and_draws_the_card():
    # Both load on demand with Settings (js/lazy.js), the builder first.
    lazy = (WWW / "js" / "lazy.js").read_text(encoding="utf-8")
    assert 'settings: ["rules", "settings"],' in lazy
    assert "js/rules.js" not in PAGE and "js/settings.js" not in PAGE
    assert "${rulesCard(S)}" in SETTINGS_JS
    assert "module.exports" in RULES.read_text(encoding="utf-8")
