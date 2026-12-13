"""What the integration's "get" actions answer with (answers.py is plain Python, loaded without
Home Assistant)."""

from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parent.parent / "custom_components" / "z2m_tracker"


@pytest.fixture(scope="module")
def answers():
    pkg = types.ModuleType("z2mt_ans")
    pkg.__path__ = [str(ROOT)]
    sys.modules["z2mt_ans"] = pkg
    spec = importlib.util.spec_from_file_location("z2mt_ans.answers", ROOT / "answers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["z2mt_ans.answers"] = module
    spec.loader.exec_module(module)
    yield module
    for name in [n for n in sys.modules if n.startswith("z2mt_ans")]:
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


def _data(*devices: dict, issues: list[dict] | None = None, stock: dict | None = None) -> dict:
    return {"devices": {d["ieee"]: d for d in devices}, "issues": issues or [], "battery_stock": stock or {}}


def _issue(ieee: str, name: str, kind: str, severity: str = "warning", **extra) -> dict:
    return {
        "ieee": ieee,
        "name": name,
        "kind": kind,
        "label": kind.title(),
        "severity": severity,
        "detail": "d",
        **extra,
    }


def test_issues_default_to_warnings_critical_first(answers):
    data = _data(
        _device("a", "Sim Door Hall", area="Hall"),
        _device("b", "Sim Plug Kitchen"),
        issues=[
            _issue("b", "Sim Plug Kitchen", "flapping"),
            _issue("a", "Sim Door Hall", "offline", critical=True),
            _issue("b", "Sim Plug Kitchen", "update", severity="info"),
        ],
    )
    rows = answers.issue_rows(data)
    assert [(r["device"], r["check"], r["critical"]) for r in rows] == [
        ("Sim Door Hall", "offline", True),
        ("Sim Plug Kitchen", "flapping", False),
    ]
    assert rows[0]["area"] == "Hall" and rows[0]["network"] == "Main"
    assert len(answers.issue_rows(data, "all")) == 3
    assert [r["check"] for r in answers.issue_rows(data, "info")] == ["update"]


def test_a_network_issue_has_no_device_record(answers):
    data = _data(issues=[_issue("network:zha", "ZHA network", "network_offline", instance="zha")])
    row = answers.issue_rows(data)[0]
    assert row["device"] == "ZHA network" and row["network"] == "ZHA" and row["area"] is None


def test_devices_by_state(answers):
    data = _data(
        _device("a", "Sim Door Hall", availability="offline"),
        _device("b", "Sim Plug Kitchen", area="Kitchen"),
        _device("c", "Sim Old", status="removed"),
        _device("d", "Coordinator", type="Coordinator"),
        _device("e", "Sim Frozen", frozen=True),
    )
    assert [r["device"] for r in answers.device_rows(data)] == ["Sim Door Hall", "Sim Plug Kitchen"]
    assert [r["device"] for r in answers.device_rows(data, "offline")] == ["Sim Door Hall"]
    assert [r["device"] for r in answers.device_rows(data, "online")] == ["Sim Plug Kitchen"]
    assert [r["device"] for r in answers.device_rows(data, "removed")] == ["Sim Old"]


def test_devices_by_area_and_network(answers):
    data = _data(
        _device("a", "Sim Plug Kitchen", area="Kitchen"),
        _device("b", "Sim Bulb Lounge", area="Lounge", instance="zha"),
    )
    assert [r["device"] for r in answers.device_rows(data, area=" kitchen ")] == ["Sim Plug Kitchen"]
    assert [r["device"] for r in answers.device_rows(data, network="ZHA")] == ["Sim Bulb Lounge"]
    assert [r["device"] for r in answers.device_rows(data, network="main")] == ["Sim Plug Kitchen"]
    assert [r["device"] for r in answers.device_rows(data, network="zigbee2mqtt")] == ["Sim Plug Kitchen"]


def test_device_rows_carry_no_private_fields(answers):
    record = _device("a", "Sim Plug Kitchen", note="key under mat", asset={"serial": "S1"}, maintenance=[{"id": 1}])
    row = answers.device_rows(_data(record))[0]
    assert "key under mat" not in json.dumps(row) and "S1" not in json.dumps(row)


def test_batteries_due_compares_need_with_stock(answers):
    data = _data(
        _device("a", "Sim Door Back", battery=9, battery_record={"type": "CR2032"}),
        _device("b", "Sim Door Hall", battery=8, battery_record={"type": "CR2032", "quantity": 2}),
        _device("c", "Sim Motion Landing", battery=11, battery_record={"type": "CR2450"}),
        _device("d", "Sim Leak Bathroom", battery=80, battery_record={"type": "AAA"}),
        stock={"CR2032": 2, "AAA": 6},
    )
    answer = answers.battery_answer(data, 30, 15)
    assert [d["device"] for d in answer["devices"]] == ["Sim Door Back", "Sim Door Hall", "Sim Motion Landing"]
    assert answer["needed"] == {"CR2032": 3, "CR2450": 1}
    assert answer["stock"] == {"CR2032": 2}
    assert answer["to_buy"] == {"CR2032": 1, "CR2450": 1}


def test_batteries_due_leaves_rechargeables_out_of_shopping(answers):
    data = _data(
        _device("a", "Sim Door Back", battery=9, battery_record={"type": "CR2032"}),
        _device("b", "Sim Remote Lounge", battery=7, battery_record={"type": "Rechargeable", "rechargeable": True}),
        stock={"CR2032": 2},
    )
    answer = answers.battery_answer(data, 30, 15)
    rows = {d["device"]: d for d in answer["devices"]}
    assert rows["Sim Remote Lounge"]["rechargeable"] is True
    assert rows["Sim Door Back"]["rechargeable"] is False
    assert answer["needed"] == {"CR2032": 1}
    assert answer["stock"] == {"CR2032": 2}
    assert answer["to_buy"] == {"CR2032": 0}


def _report_data() -> dict:
    record = _device(
        "0xf00dcafe00000001",
        "Sim Plug Kitchen",
        area="Kitchen",
        model="SW-PLUG-01",
        note="key under mat",
        asset={"serial": "S1"},
        metrics={"lqi_24h": 189.9, "lqi_spark": [[1, 2]]},
        routing={"parent": "0xf00dcafe00000000", "depth": 1, "neighbours": [{}, {}]},
        outages=[{"start": f"2026-06-01T12:00:{n:02d}+00:00", "end": None} for n in range(30)],
        issues=[{"kind": "flapping", "severity": "warning", "detail": "Sim Plug Kitchen went offline 5 times."}],
        muted={"late": {}},
    )
    events = [
        {"time": "t1", "ieee": "0xf00dcafe00000001", "kind": "renamed", "detail": "Old → Sim Plug Kitchen"},
        {"time": "t2", "ieee": "0xf00dcafe00000002", "kind": "offline", "detail": ""},
    ]
    return {"devices": {record["ieee"]: record}, "events": events}


def test_device_report_redacted_names_nothing(answers):
    report = answers.device_report(_report_data(), "0xf00dcafe00000001", "2.8.0", "2.8.0")
    text = json.dumps(report)
    for private in ("Sim Plug Kitchen", "0xf00dcafe", "Kitchen", "key under mat", "S1", "Main"):
        assert private not in text, private
    assert report["model"] == "SW-PLUG-01" and report["lqi_24h"] == 189.9
    assert report["outage_count"] == 30 and len(report["outages"]) == 20
    assert report["issues"] == [{"check": "flapping", "severity": "warning", "detail": answers.REDACTED}]
    assert [e["kind"] for e in report["events"]] == ["renamed"]
    assert report["muted_checks"] == ["late"] and report["routing"]["neighbours"] == 2


def test_device_report_in_full_still_leaves_out_note_and_asset(answers):
    report = answers.device_report(_report_data(), "0xf00dcafe00000001", "2.8.0", "2.8.0", redact=False)
    text = json.dumps(report)
    assert report["friendly_name"] == "Sim Plug Kitchen" and report["area"] == "Kitchen"
    assert report["routing"]["parent"] == "0xf00dcafe00000000"
    assert "key under mat" not in text and "S1" not in text and "lqi_spark" not in text


def test_every_action_has_a_name_and_its_fields_described():
    """Each action in services.yaml needs its texts in strings.json and the English file (hassfest
    checks the same)."""
    services = yaml.safe_load((ROOT / "services.yaml").read_text())
    for name in ("strings.json", "translations/en.json"):
        texts = json.loads((ROOT / name).read_text())["services"]
        assert set(services) == set(texts), name
        for action, spec in services.items():
            assert set((spec or {}).get("fields") or {}) == set(texts[action].get("fields") or {}), (name, action)
