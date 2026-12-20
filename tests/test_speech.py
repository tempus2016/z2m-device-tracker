"""What Shepherd says through Assist, and which device a spoken name means (speech.py is plain
Python, loaded without Home Assistant)."""

from __future__ import annotations

import importlib.util
import re
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent / "custom_components" / "z2m_tracker"
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def speech():
    pkg = types.ModuleType("z2mt_speech")
    pkg.__path__ = [str(ROOT)]
    sys.modules["z2mt_speech"] = pkg
    spec = importlib.util.spec_from_file_location("z2mt_speech.speech", ROOT / "speech.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["z2mt_speech.speech"] = module
    spec.loader.exec_module(module)
    yield module
    for name in [n for n in sys.modules if n.startswith("z2mt_speech")]:
        sys.modules.pop(name, None)


def _device(ieee: str, name: str, **extra) -> dict:
    return {
        "ieee": ieee,
        "friendly_name": name,
        "status": "active",
        "availability": "online",
        "instance": "zigbee2mqtt",
        "type": "EndDevice",
        **extra,
    }


def _data(*devices: dict, issues: list[dict] | None = None, stock: dict | None = None, **extra) -> dict:
    return {
        "devices": {d["ieee"]: d for d in devices},
        "issues": issues or [],
        "battery_stock": stock or {},
        **extra,
    }


def _issue(ieee: str, name: str, label: str, severity: str = "warning", **extra) -> dict:
    return {
        "ieee": ieee,
        "name": name,
        "kind": label.lower().replace(" ", "_"),
        "label": label,
        "severity": severity,
        "detail": "0xf00dcafe00000001 **detail**",
        **extra,
    }


def _speakable(text: str) -> None:
    assert text and text == text.strip()
    assert not re.search(r"[*_`#|\[\]]|0x[0-9a-f]{4}|\d\.\d|  ", text), text


# ---------------------------------------------------------------- device names


def _house() -> dict:
    return _data(
        _device("a", "Sim Door Hall"),
        _device("b", "Sim Door Back"),
        _device("c", "sim_plug-kitchen", ha_name="Kitchen Kettle"),
        _device("d", "Sim Motion Landing"),
        _device("e", "Sim Old Door", status="removed"),
        _device("f", "Coordinator", type="Coordinator"),
        _device("g", "Sim Frozen Door", frozen=True),
    )


def test_exact_name_ignores_case_and_punctuation(speech):
    match = speech.match_device(_house(), "the SIM plug, kitchen!")
    assert match.ieee == "c" and match.name == "sim_plug-kitchen"
    assert speech.match_device(_house(), "sim door hall").ieee == "a"


def test_home_assistant_name_matches_too(speech):
    assert speech.match_device(_house(), "my kitchen kettle").ieee == "c"


def test_unique_part_of_a_name_matches(speech):
    assert speech.match_device(_house(), "landing").ieee == "d"
    assert speech.match_device(_house(), "motion landing").ieee == "d"
    # All the words, in another order.
    assert speech.match_device(_house(), "hall door").ieee == "a"


def test_exact_name_wins_over_a_longer_one(speech):
    data = _data(_device("a", "Sim Door"), _device("b", "Sim Door Hall"))
    assert speech.match_device(data, "Sim Door").ieee == "a"


def test_several_matches_are_ambiguous_and_named(speech):
    match = speech.match_device(_house(), "door")
    assert match.ieee is None and match.ambiguous
    # Removed, frozen and the coordinator are never offered.
    assert match.suggestions == ["Sim Door Back", "Sim Door Hall"]
    text = speech.no_match_speech(match)
    assert text == "More than one device matches door: Sim Door Back or Sim Door Hall. Which one?"


def test_ambiguous_offers_at_most_three(speech):
    data = _data(*[_device(str(i), f"Sim Bulb {i}") for i in range(6)])
    match = speech.match_device(data, "bulb")
    assert match.ambiguous and len(match.suggestions) == 3


def test_no_match_offers_close_names(speech):
    match = speech.match_device(_house(), "sim dor hal")
    assert match.ieee is None and not match.ambiguous
    assert "Sim Door Hall" in match.suggestions and len(match.suggestions) <= 3
    assert speech.no_match_speech(match).startswith("Shepherd has no device called sim dor hal. Did you mean ")


def test_no_match_at_all(speech):
    match = speech.match_device(_house(), "weather")
    assert match.ieee is None and match.suggestions == []
    assert speech.no_match_speech(match) == "Shepherd has no device called weather."
    assert speech.no_match_speech(speech.match_device(_house(), " ")) == speech.NO_DEVICE_NAME


def test_two_devices_with_one_name_are_ambiguous(speech):
    data = _data(_device("a", "Sim Plug"), _device("b", "Sim Plug", instance="zha"))
    assert speech.match_device(data, "sim plug").ambiguous


def test_join_names(speech):
    assert speech.join_names([]) == ""
    assert speech.join_names(["A"]) == "A"
    assert speech.join_names(["A", "B"]) == "A and B"
    assert speech.join_names(["A", "B", "C"], "or") == "A, B or C"


# ---------------------------------------------------------------- problems


def test_no_problems(speech):
    assert speech.problems_speech(_data(_device("a", "Sim Door Hall"))) == "No devices have problems."
    data = _data(_device("a", "Sim Door Hall"), issues=[_issue("a", "Sim Door Hall", "Update", "info")])
    assert speech.problems_speech(data) == "No devices have problems. Shepherd has 1 smaller note in its Health tab."


def test_one_problem(speech):
    data = _data(_device("a", "Sim Door Hall"), issues=[_issue("a", "Sim Door Hall", "Offline")])
    assert speech.problems_speech(data) == "1 device has a problem. Sim Door Hall: offline."


def test_problems_name_the_worst_few_then_count_the_rest(speech):
    devices = [_device(str(i), f"Sim Bulb {i}") for i in range(7)]
    issues = [_issue(str(i), f"Sim Bulb {i}", "Weak signal") for i in range(7)]
    issues.append(_issue("6", "Sim Bulb 6", "Offline", critical=True))
    issues.append(_issue("6", "Sim Bulb 6", "LQI stuck"))
    text = speech.problems_speech(_data(*devices, issues=issues))
    assert text == (
        "7 devices have problems. Sim Bulb 6: offline, weak signal and LQI stuck. Sim Bulb 0: weak signal. "
        "Sim Bulb 1: weak signal. Sim Bulb 2: weak signal. And 3 more."
    )
    _speakable(text)


def test_offline(speech):
    assert speech.offline_speech(_data(_device("a", "Sim Door Hall"))) == "Nothing is offline."
    data = _data(_device("a", "Sim Door Hall", availability="offline"), _device("b", "Sim Plug Kitchen"))
    assert speech.offline_speech(data) == "1 device is offline: Sim Door Hall."
    many = _data(*[_device(str(i), f"Sim Bulb {i}", availability="offline") for i in range(6)])
    assert speech.offline_speech(many) == (
        "6 devices are offline: Sim Bulb 0, Sim Bulb 1, Sim Bulb 2 and Sim Bulb 3. And 2 more."
    )


# ---------------------------------------------------------------- batteries


def test_no_batteries_due(speech):
    data = _data(_device("a", "Sim Door Hall", battery=80, battery_record={"type": "CR2032"}))
    assert speech.batteries_speech(data, 15) == "No batteries are due in the next 30 days."


def test_batteries_by_type_with_stock(speech):
    data = _data(
        _device("a", "Sim Door Back", battery=9, battery_record={"type": "CR2032"}),
        _device("b", "Sim Door Hall", battery=8, battery_record={"type": "CR2032", "quantity": 2}),
        _device(
            "c",
            "Sim Motion Landing",
            battery=40,
            battery_record={"type": "AAA"},
            metrics={"battery_estimate_days": 12.4},
        ),
        _device("d", "Sim Leak Bathroom", battery=80, battery_record={"type": "AAA"}),
        _device("e", "Sim Button", battery=5, battery_record={}),
        stock={"CR2032": 2, "AAA": 6},
    )
    text = speech.batteries_speech(data, 15)
    assert text == (
        "4 devices need a battery in the next 30 days. "
        "You need 3 CR2032, 2 in stock, 1 to buy; 1 AAA, 6 in stock, nothing to buy; 1 of an unknown type. "
        "Soonest: Sim Button, now; Sim Door Back, now; Sim Door Hall, now; Sim Motion Landing, in about 12 days."
    )
    _speakable(text)


def test_batteries_count_the_rest(speech):
    devices = [_device(str(i), f"Sim Door {i}", battery=5, battery_record={"type": "CR2032"}) for i in range(6)]
    text = speech.batteries_speech(_data(*devices), 15)
    assert text.startswith("6 devices need a battery in the next 30 days. You need 6 CR2032. Soonest: ")
    assert text.endswith(" And 2 more.")


def test_rechargeable_devices_are_charged_not_bought(speech):
    data = _data(
        _device("a", "Sim Door Back", battery=9, battery_record={"type": "CR2032"}),
        _device("b", "Sim Remote Lounge", battery=7, battery_record={"type": "Rechargeable", "rechargeable": True}),
        stock={"CR2032": 0},
    )
    text = speech.batteries_speech(data, 15)
    assert text == (
        "2 devices need a battery in the next 30 days. "
        "You need 1 CR2032, 0 in stock, 1 to buy. 1 only needs charging. "
        "Soonest: Sim Door Back, now; Sim Remote Lounge, now."
    )
    _speakable(text)


def test_only_rechargeables_due(speech):
    data = _data(
        _device("b", "Sim Remote Lounge", battery=7, battery_record={"type": "Rechargeable", "rechargeable": True}),
    )
    text = speech.batteries_speech(data, 15)
    assert text == (
        "1 device needs a battery in the next 30 days. It only needs charging. Soonest: Sim Remote Lounge, now."
    )
    assert "buy" not in text and "You need" not in text


# ---------------------------------------------------------------- one device


def test_device_online_with_battery(speech):
    record = _device(
        "a",
        "Sim Door Hall",
        lqi=40,
        battery=79.6,
        metrics={"lqi_24h": 141.7, "battery_estimate_days": 203.2},
        outages=[
            {"start": "2026-11-01T10:00:00+00:00", "end": "2026-11-01T11:00:00+00:00"},
            {"start": "2026-12-01T10:00:00+00:00", "end": "2026-12-01T11:00:00+00:00"},
            {"start": "2026-12-02T10:00:00+00:00", "end": "2026-12-02T11:00:00+00:00"},
        ],
    )
    text = speech.device_speech(_data(record), "a", NOW)
    assert text == (
        "Sim Door Hall is online. Its signal is strong, link quality 142. It dropped out 2 times in the last 7 days. "
        "Its battery is at 80 percent, about 7 months left."
    )
    _speakable(text)


def test_device_offline_with_problems(speech):
    record = _device(
        "a",
        "Sim Plug Kitchen",
        availability="offline",
        availability_since="2026-12-03T07:00:00+00:00",
        lqi=20,
        outages=[{"start": "2026-12-03T07:00:00+00:00", "end": None}],
    )
    data = _data(
        record,
        issues=[
            _issue("a", "Sim Plug Kitchen", "Offline"),
            _issue("a", "Sim Plug Kitchen", "Update", "info"),
            _issue("b", "Sim Other", "Weak signal"),
        ],
    )
    assert speech.device_speech(data, "a", NOW) == (
        "Sim Plug Kitchen has been offline for about 5 hours. It dropped out 1 time in the last 7 days. "
        "Open problem: offline."
    )


def test_device_offline_spans(speech):
    def said(since: str) -> str:
        record = _device("a", "Sim Plug", availability="offline", availability_since=since)
        return speech.device_speech(_data(record), "a", NOW)

    assert said("2026-12-03T11:40:00+00:00") == "Sim Plug has been offline for about 20 minutes."
    assert said("2026-11-28T12:00:00+00:00") == "Sim Plug has been offline for about 5 days."
    assert said("") == "Sim Plug is offline."


def test_device_wifi_signal_and_low_battery(speech):
    record = _device("a", "Sim Sensor", rssi=-81.4, battery=4, battery_low=True)
    assert speech.device_speech(_data(record), "a", NOW) == (
        "Sim Sensor is online. Its signal is weak, -81 dBm. No drop-outs in the last 7 days. "
        "Its battery is at 4 percent and it reports the battery as low."
    )


def test_device_with_little_data(speech):
    record = _device("a", "Sim New", availability=None)
    assert speech.device_speech(_data(record), "a", NOW) == (
        "Shepherd doesn't know yet whether Sim New is online. No drop-outs in the last 7 days."
    )


# ---------------------------------------------------------------- network score


def _score(score: int, **extra) -> dict:
    return {
        "score": score,
        "online": 20,
        "total": 20,
        "lqi": 120,
        "backup": 10,
        "backup_of": 10,
        "problems": 0,
        "parts": {"online": 1.0, "lqi": 1.0, "backup": 1.0, "problems": 1.0},
        "week": None,
        **extra,
    }


def test_no_score(speech):
    assert speech.score_speech(_data()) == "Shepherd has no network score yet."
    assert speech.score_speech(_data(mesh_scores={"zigbee2mqtt": {"score": None}})) == (
        "Shepherd has no network score yet."
    )


def test_perfect_score_names_nothing(speech):
    assert speech.score_speech(_data(mesh_scores={"zigbee2mqtt": _score(100)})) == (
        "Your network score is 100 out of 100."
    )


def test_score_names_the_part_that_costs_most(speech):
    entry = _score(
        84,
        online=18,
        parts={"online": 0.9, "lqi": 0.9, "backup": 0.8, "problems": 0.6},
        problems=2,
        week={"score": 88},
    )
    assert speech.score_speech(_data(mesh_scores={"zigbee2mqtt": entry})) == (
        "Your network score is 84 out of 100, down 4 points from a week ago. "
        "The main thing pulling it down: there are 2 open warnings."
    )
    offline = _score(80, online=10, parts={"online": 0.5, "lqi": 1.0, "backup": 1.0, "problems": 1.0})
    assert speech.score_speech(_data(mesh_scores={"zigbee2mqtt": offline})).endswith(
        "The main thing pulling it down: 10 of 20 devices are offline."
    )
    backup = _score(96, backup=8, parts={"online": 1.0, "lqi": 1.0, "backup": 0.8, "problems": 1.0})
    assert speech.score_speech(_data(mesh_scores={"zigbee2mqtt": backup})).endswith(
        "The main thing pulling it down: 2 devices depend on a single router."
    )
    lqi = _score(90, lqi=50, parts={"online": 1.0, "lqi": 0.5, "problems": 1.0}, backup=None, backup_of=None)
    assert speech.score_speech(_data(mesh_scores={"zigbee2mqtt": lqi})).endswith(
        "The main thing pulling it down: link quality is low, 50 on average."
    )


def test_one_score_per_network(speech):
    data = _data(mesh_scores={"zigbee2mqtt": _score(91, week={"score": 90}), "zha": _score(100)})
    text = speech.score_speech(data)
    assert text == (
        "The Main network scores 91 out of 100, up 1 point from a week ago. The ZHA network scores 100 out of 100."
    )
    _speakable(text)


# ---------------------------------------------------------------- battery change


def test_battery_replaced_confirms(speech):
    assert speech.battery_replaced_speech("Sim Door Hall") == "OK, I recorded a new battery for Sim Door Hall today."
    assert speech.battery_replace_failed_speech("Sim Door Hall", "Invalid device or date.") == (
        "Shepherd couldn't record the battery change for Sim Door Hall: Invalid device or date."
    )


# ---------------------------------------------------------------- sentences


def test_every_intent_has_sentences_without_punctuation(speech):
    intents = {getattr(speech, name) for name in dir(speech) if name.startswith("INTENT_")}
    assert set(speech.SENTENCES) == intents
    for sentences in speech.SENTENCES.values():
        assert sentences
        for sentence in sentences:
            # Home Assistant's matcher drops the punctuation of what was said, so a template has none
            # but the apostrophe inside a word.
            assert re.fullmatch(r"[a-z' \[\]()|{}]+", sentence), sentence


def _named() -> dict:
    return _data(
        _device("a", "Sim Door Hall"),
        _device("b", "sim_plug-kitchen", ha_name="Kitchen Kettle"),
        _device("c", "Sim Motion Landing"),
        _device("d", "Dad\u2019s Lamp"),
        _device("e", "Sim Old Door", status="removed"),
        _device("f", "Coordinator", type="Coordinator"),
        _device("g", "Sim Frozen Door", frozen=True),
    )


def _sentences(speech, data: dict | None = None) -> dict[str, list[str]]:
    """Every intent's sentences as the integration registers them."""
    return {
        **speech.SENTENCES,
        speech.INTENT_DEVICE_STATUS: speech.device_status_sentences(_named() if data is None else data),
    }


def test_how_is_lists_the_devices_on_a_network(speech):
    assert speech.device_status_sentences(_named()) == [
        "(how is|how's|hows) [the|my] "
        "(dad's lamp|dads lamp|kitchen kettle|sim door hall|sim motion landing|sim plug kitchen) doing",
        "shepherd (status|report) (of|for|on) [the|my] {device}",
    ]


def test_without_devices_only_the_explicit_sentence(speech):
    explicit = ["shepherd (status|report) (of|for|on) [the|my] {device}"]
    assert speech.device_status_sentences({}) == explicit
    assert speech.device_status_sentences(_data(_device("a", "Sim Old", status="removed"))) == explicit
    assert speech.device_status_sentences(_data(_device("a", "?!"))) == explicit
    # Not changed by building a list.
    assert speech.SENTENCES[speech.INTENT_DEVICE_STATUS] == explicit


HOSTILE = ["a|b", "x (y)", "[z]", "{q}", "<r>", "!!!", "@home; back\\slash", "'quoted'", "nul\x00l", "Sim 3.5 Sensor"]


def test_names_lose_everything_that_is_template_syntax(speech):
    data = _data(*[_device(str(i), name) for i, name in enumerate(HOSTILE)])
    how_is = speech.device_status_sentences(data)[0]
    assert how_is == ("(how is|how's|hows) [the|my] (a b|home back slash|nul l|q|quoted|r|sim 3 5 sensor|x y|z) doing")
    assert speech.sentence_names("Dad's 'best' lamp") == {"dad's best lamp", "dads best lamp"}
    assert speech.sentence_names("...") == set()


def test_names_are_capped(speech):
    assert speech.sentence_names("x" * 61) == set()
    assert speech.sentence_names("x" * 60) == {"x" * 60}
    data = _data(*[_device(str(i), f"Sim Bulb {i:04}") for i in range(620)])
    how_is = speech.device_status_sentences(data)[0]
    assert how_is.count("|") == 2 + 1 + 499
    assert "sim bulb 0499" in how_is and "sim bulb 0500" not in how_is
    # The same list whatever order the app sends the devices in.
    again = _data(*[_device(str(i), f"Sim Bulb {i:04}") for i in reversed(range(620))])
    assert speech.device_status_sentences(again)[0] == how_is


def test_hostile_names_make_a_template_the_matcher_parses(speech):
    pytest.importorskip("hassil")
    from hassil import Intents, recognize_all

    data = _data(*[_device(str(i), name) for i, name in enumerate(HOSTILE)])
    how_is = speech.device_status_sentences(data)[0]
    intents = Intents.from_dict({"language": "en", "intents": {"Status": {"data": [{"sentences": [how_is]}]}}})
    assert [r.intent.name for r in recognize_all("How is the x y doing?", intents)] == ["Status"]
    assert list(recognize_all("how is the x doing", intents)) == []


def test_device_from_question(speech):
    assert speech.device_from_question("How is the Sim Door Hall doing?") == "sim door hall"
    assert speech.device_from_question("how's my sim_plug-kitchen doing") == "sim plug kitchen"
    assert speech.device_from_question("Hows Dad\u2019s lamp doing?!") == "dad s lamp"
    assert speech.device_from_question("how is the doing doing") == "doing"
    assert speech.device_from_question("shepherd status of sim door hall") == ""
    assert speech.device_from_question("") == ""
    # What it gives is what match_device takes.
    assert speech.match_device(_named(), speech.device_from_question("How is Dad's lamp doing?")).ieee == "d"
    assert speech.match_device(_named(), speech.device_from_question("how is dads lamp doing")).ieee == "d"


@pytest.mark.parametrize(
    ("said", "intent", "device"),
    [
        ("Which devices have problems?", "ShepherdProblems", None),
        ("Do any of my devices have issues", "ShepherdProblems", None),
        ("Is anything offline?", "ShepherdOffline", None),
        ("which devices are offline", "ShepherdOffline", None),
        ("Which batteries are due?", "ShepherdBatteriesDue", None),
        ("What batteries do I need to buy?", "ShepherdBatteriesDue", None),
        ("How is the Sim Door Hall doing?", "ShepherdDeviceStatus", "Sim Door Hall"),
        ("shepherd status of sim plug kitchen", "ShepherdDeviceStatus", "sim plug kitchen"),
        ("What is my network score?", "ShepherdNetworkScore", None),
        ("What's the mesh score", "ShepherdNetworkScore", None),
        ("How's my sim plug kitchen doing?", "ShepherdDeviceStatus", "sim plug kitchen"),
        ("how is sim_plug-kitchen doing", "ShepherdDeviceStatus", "sim plug kitchen"),
        ("How is Dad's lamp doing?", "ShepherdDeviceStatus", "dad s lamp"),
        ("how is dads lamp doing", "ShepherdDeviceStatus", "dads lamp"),
        ("how is the kitchen kettle doing", "ShepherdDeviceStatus", "kitchen kettle"),
        ("How is the weather doing?", None, None),
        ("how is door doing", None, None),
        ("how is the sim old door doing", None, None),
        ("shepherd status of kitchen plug", "ShepherdDeviceStatus", "kitchen plug"),
        ("Shepherd report on the weather", "ShepherdDeviceStatus", "weather"),
        ("I changed the battery in the Sim Door Hall", "ShepherdBatteryReplaced", "Sim Door Hall"),
        (
            "I have just replaced the batteries in my sim motion landing",
            "ShepherdBatteryReplaced",
            "sim motion landing",
        ),
        ("What went wrong on the network last night?", "ShepherdIncidents", None),
        ("Were there any incidents today", "ShepherdIncidents", None),
        ("Shepherd map advice", "ShepherdMapAdvice", None),
        ("Where should I add a router?", "ShepherdMapAdvice", None),
        ("Which router should the sim motion hall use?", "ShepherdMapAdvice", "sim motion hall"),
        ("Shepherd mute the sim plug garage until tomorrow", "ShepherdMuteDevice", "sim plug garage"),
        ("shepherd ignore sim plug garage for a day", "ShepherdMuteDevice", "sim plug garage"),
        # Without "Shepherd" or a time, muting is left to Home Assistant (a media player, say).
        ("mute the sim plug garage", None, None),
        ("Add CR2032 batteries to the battery list", "ShepherdAddBatteryToShoppingList", None),
        ("Shepherd add a CR2032 to my shopping list", "ShepherdAddBatteryToShoppingList", None),
        # Home Assistant's own shopping list keeps its sentence.
        ("Add milk to my shopping list", None, None),
        ("add batteries to the shopping list", None, None),
    ],
)
def test_sentences_match_with_home_assistants_matcher(speech, said, intent, device):
    """The same build Home Assistant's default agent makes of sentence triggers. Needs hassil,
    which the suite doesn't install: run with `--with hassil` to include it."""
    pytest.importorskip("hassil")
    from hassil import Intents, recognize_all
    from hassil.intents import WildcardSlotList

    intents = Intents.from_dict(
        {
            "language": "en",
            "intents": {name: {"data": [{"sentences": sentences}]} for name, sentences in _sentences(speech).items()},
        }
    )
    for slot in ("device", "battery"):
        intents.slot_lists[slot] = WildcardSlotList(slot)
    results = list(recognize_all(said, intents))
    assert {r.intent.name for r in results} == ({intent} if intent else set())
    if device and "device" in results[0].entities:
        assert str(results[0].entities["device"].value).strip() == device
    elif device:
        # A listed name: the match carries no device, the text does.
        assert speech.device_from_question(said) == device.lower()


def test_score_speech_with_many_networks_explains_only_the_lowest(speech):
    def entry(score, warnings):
        return {"score": score, "problems": warnings, "parts": {"online": 1.0, "problems": 0.4}}

    scores = {"zigbee2mqtt": entry(80, 9), "wifi": entry(85, 2), "zwave": entry(69, 3)}
    text = speech.score_speech({"mesh_scores": scores})
    assert text.count("pulling it down") <= 1
    assert "69 out of 100" in text
