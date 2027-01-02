"""What a newer Zigbee2MQTT changes for this home (z2m_releases.py)."""

from __future__ import annotations

import io
import json

import pytest
import z2m_releases as zr
from conftest import send, z2m_device

NET = "zigbee2mqtt"
NEW = """# Notes
- **deCONZ adapters:** Changed the default `baudrate`. See [the guide](https://example.com/x).

# Improvements
- [#1](https://github.com/Koenkk/zigbee-herdsman-converters/issues/1) SimWorks SW-PLUG-01 and SW-PLUG-02: expose `x` (@a-b, @c)
- [#2](https://github.com/Koenkk/zigbee-herdsman/issues/2) Ember: larger rollover (@Nerivec)
- [#3](https://github.com/Koenkk/zigbee-herdsman/issues/3) Z-Stack: fix a retry (@x)

# Fixes
- [#4](https://github.com/Koenkk/zigbee2mqtt/issues/4) SimWorks SW-PLUG-01-B: fix power (@x)
- [#5](https://github.com/Koenkk/zigbee2mqtt/issues/5) SimWorks SW-TH*-Z: fix humidity (@x)
- [#6](https://github.com/Koenkk/zigbee2mqtt/issues/6) Support micro transactions (@x)

# New supported devices
This release adds support for 1 device:
- [#7](https://github.com/Koenkk/zigbee2mqtt/issues/7) `_TZE284_simsim` Tuya Presence sensor (@x)

# Fixed device detections
- [#8](https://github.com/Koenkk/zigbee2mqtt/issues/8) Detect `plug.v2` as SimWorks SW-PLUG-01 (@x)
"""


def device(ieee: str, model: str, vendor: str = "SimWorks", codes: tuple[str, ...] = ()) -> dict:
    return {"ieee": ieee, "name": f"Sim {ieee}", "vendor": vendor, "model": model, "codes": list(codes)}


def releases() -> list[dict]:
    return zr.parse_releases(
        [
            {"tag_name": "2.14.0", "published_at": "2026-09-01T00:00:00Z", "body": "# Fixes\n- SW-PLUG-01: old fix"},
            {
                "tag_name": "2.15.1",
                "published_at": "2027-01-10T00:00:00Z",
                "body": "# Breaking changes\n- SW-PLUG-01 off",
            },
            {"tag_name": "2.15.0", "published_at": "2027-01-01T00:00:00Z", "body": NEW},
            {"tag_name": "3.0.0", "prerelease": True, "body": NEW},
            {"tag_name": "3.0.0-dev", "body": NEW},
            {"tag_name": None},
            "junk",
        ]
    )


def test_the_notes_are_read_line_by_line():
    found = releases()
    assert [r["version"] for r in found] == ["2.15.1", "2.15.0", "2.14.0"]
    items = found[1]["items"]
    assert items[0] == {
        "kind": "note",
        "text": "deCONZ adapters: Changed the default `baudrate`. See the guide.",
        "url": None,
    }
    assert items[1]["text"] == "SimWorks SW-PLUG-01 and SW-PLUG-02: expose `x`"
    assert items[1]["url"].endswith("/issues/1") and items[1]["kind"] == "new"
    assert len(items) == 9 and zr.parse_releases({"message": "rate limit"}) == []


def test_only_this_homes_models_and_adapter():
    devices = [device("a", "SW-PLUG-01"), device("b", "SW-PLUG-01"), device("c", "SW-TH2-Z"), device("d", "Micro")]
    devices.append(device("e", "TS0601", "Tuya", ("TS0601", "_TZE284_simsim")))
    found = zr.preview(releases(), "2.14.0", devices, "EmberZNet")
    assert [n["version"] for n in found["newer"]] == ["2.15.1", "2.15.0"] and found["latest"] == "2.15.1"
    assert [(m["model"], len(m["devices"]), [i["url"][-1] for i in m["lines"]]) for m in found["models"]] == [
        ("SW-PLUG-01", 2, ["1"]),
        ("SW-TH2-Z", 1, ["5"]),
        ("TS0601", 1, ["7"]),
    ]
    assert [i["url"][-1] for i in found["adapter"]] == ["2"]
    assert [n["version"] for n in found["notes"]] == ["2.15.1"], "the other is for deCONZ"
    assert found["other"] == 5 and not found["older"]


def test_up_to_date_and_far_behind():
    assert len(zr.preview(releases(), "2.14.0", [], None)["notes"]) == 2
    same = zr.preview(releases(), "2.15.1", [device("a", "SW-PLUG-01")], None)
    assert same["newer"] == [] and same["models"] == [] and same["notes"] == []
    assert zr.preview(releases(), "1.40.2", [], "zStack3x0")["older"]
    assert zr.preview(releases(), "2.14.0-dev", [], "zStack3x0")["adapter"][0]["url"].endswith("/3")


def test_a_newly_supported_device_can_quote_the_model():
    body = "# New supported devices\n- `SW-TRV-1` SimWorks Radiator valve\n# Fixed device detections\n- Detect `SW-TRV-1` as X"
    found = zr.preview(
        zr.parse_releases([{"tag_name": "2.15.0", "body": body}]),
        "2.14.0",
        [device("a", "SW-TRV-1", codes=("TRV001",)), device("b", "SW-TRV-10", codes=("TRV010",))],
        None,
    )
    assert [(m["model"], [x["kind"] for x in m["lines"]]) for m in found["models"]] == [("SW-TRV-1", ["support"])]
    assert found["other"] == 1, "a detection is about the code"


@pytest.mark.parametrize(
    ("text", "vendor", "model", "want"),
    [
        ("Aqara SSM-U01: expose", "Aqara", "SSM-U01", True),
        ("Aqara SSM-U012: expose", "Aqara", "SSM-U01", False),
        ("Moes GM25TEQ-TYZ-2/25: expose", "Moes", "GM25TEQ-TYZ-2/25", True),
        ("Micro Duo: expose", "Heatzy", "Micro", False),
        ("Heatzy Micro: expose", "Heatzy", "Micro", True),
        ("anything", "X", "", False),
        ("A1 B", "X", "A1", False),
    ],
)
def test_when_a_line_names_a_model(text, vendor, model, want):
    assert zr.names_model(text, vendor, model) is want


def test_the_tracker_gives_its_devices(tracker, clock):
    definition = {"model": "SW-PLUG-01", "vendor": "SimWorks", "exposes": []}
    send(tracker, "bridge/devices", [z2m_device("0xf00dcafe00000001", "Sim Plug", "Router", definition=definition)])
    assert tracker.upgrade_preview(NET, releases())["refused"], "no version yet"
    send(tracker, "bridge/info", {"version": "2.14.0", "coordinator": {"type": "EmberZNet"}})
    send(tracker, "bridge/converters", [{"name": "mine.js", "code": "x"}])
    result = tracker.upgrade_preview(NET, releases())
    assert result["ok"] and result["version"] == "2.14.0" and result["own_code"] == ["mine.js"]
    assert result["models"][0]["devices"] == [{"ieee": "0xf00dcafe00000001", "name": "Sim Plug"}]
    assert tracker.upgrade_preview(NET, [])["error"] == zr.NO_NEWS
    assert tracker.upgrade_preview("zha", releases())["refused"]


def test_github_is_asked_once_an_hour_and_told_nothing(monkeypatch):
    asked, now, body = [], [10_000.0], [json.dumps([{"tag_name": "2.15.0", "body": NEW}]).encode()]

    def urlopen(request, timeout):
        asked.append(request)
        if body[0] is None:
            raise OSError("offline")
        return io.BytesIO(body[0])

    monkeypatch.setattr(zr.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(zr.time, "time", lambda: now[0])
    store = zr.Releases()
    assert len(store.get()) == 1 and len(store.get()) == 1 and len(asked) == 1
    assert asked[0].full_url == zr.URL and asked[0].data is None
    assert asked[0].headers == {"User-agent": "z2m-tracker", "Accept": "application/vnd.github+json"}
    now[0] += 3601
    body[0] = None
    assert len(store.get()) == 1, "the old ones stay when GitHub is away"
    store.get()
    assert len(asked) == 2, "and it isn't asked again at once"
    body[0] = b"not json"
    assert zr.Releases().get() == []
