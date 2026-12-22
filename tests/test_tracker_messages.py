"""Tracker.handle_message: device list diffs, events, availability, state and bindings."""

from __future__ import annotations

from conftest import COORD, PLUG, ROUTER_A, SENSOR, coordinator, events_of, send, z2m_device

# A second coordinator address, as after re-forming the network on a re-flashed adapter.
COORD_NEW = "0x00124b0000c00002"

# ------------------------------------------------------------------ bridge/devices


def test_first_list_records_devices_without_events(tracker, clock):
    send(tracker, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Hall sensor")])
    rec = tracker.data["devices"][SENSOR]
    assert rec["friendly_name"] == "Hall sensor"
    assert rec["first_seen"] == clock.iso()
    assert rec["model"] == "FK-1"
    assert rec["vendor"] == "FakeCo"
    assert rec["features"] == ["temperature"]
    assert rec["sources"] == ["Z2M live"]
    assert rec["status"] == "active"
    # The first list after start-up is the baseline, not a burst of "added" events.
    assert events_of(tracker) == []
    assert tracker.lists_ready.is_set()
    assert tracker.names["zigbee2mqtt"] == {"Coordinator": COORD, "Hall sensor": SENSOR}


def test_uppercase_ieee_is_normalised(tracker):
    send(tracker, "bridge/devices", [z2m_device(SENSOR.upper().replace("0X", "0x"), "Hall sensor")])
    assert SENSOR in tracker.data["devices"]


def test_join_rename_leave_and_rejoin(tracker, clock):
    send(tracker, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Hall sensor")])
    revision = tracker.revision

    clock.advance(minutes=5)
    send(tracker, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Hall sensor"), z2m_device(PLUG, "Lamp")])
    assert [(e["ieee"], e["detail"]) for e in events_of(tracker, "added")] == [
        (PLUG, "Appeared in the Z2M device list")
    ]
    assert tracker.revision > revision

    clock.advance(minutes=5)
    send(tracker, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Landing sensor"), z2m_device(PLUG, "Lamp")])
    renamed = events_of(tracker, "renamed")
    assert [e["detail"] for e in renamed] == ["Hall sensor → Landing sensor"]
    names = tracker.data["devices"][SENSOR]["names"]
    assert [(n["name"], n["until"]) for n in names] == [("Hall sensor", clock.iso()), ("Landing sensor", None)]
    assert tracker.names["zigbee2mqtt"]["Landing sensor"] == SENSOR
    assert "Hall sensor" not in tracker.names["zigbee2mqtt"]

    clock.advance(minutes=5)
    send(tracker, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Landing sensor")])
    plug = tracker.data["devices"][PLUG]
    assert plug["status"] == "removed"
    assert plug["removed_at"] == clock.iso()
    assert [e["ieee"] for e in events_of(tracker, "removed")] == [PLUG]

    clock.advance(minutes=5)
    send(tracker, "bridge/devices", [coordinator(), z2m_device(SENSOR, "Landing sensor"), z2m_device(PLUG, "Lamp")])
    assert plug["status"] == "active"
    assert plug["removed_at"] is None
    assert [e["ieee"] for e in events_of(tracker, "rejoined")] == [PLUG]


def test_rename_back_reopens_old_name(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "A")])
    clock.advance(60)
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "B")])
    clock.advance(60)
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "A")])
    names = tracker.data["devices"][SENSOR]["names"]
    assert [(n["name"], n["until"] is None) for n in names] == [("A", True), ("B", False)]


def test_model_change_event(tracker):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "S")])
    other = z2m_device(SENSOR, "S")
    other["definition"] = {**other["definition"], "model": "FK-2"}
    send(tracker, "bridge/devices", [other])
    assert [e["detail"] for e in events_of(tracker, "model changed")] == ["FK-1 → FK-2"]


def test_device_moving_between_networks(make_tracker):
    t = make_tracker(base_topics=["zigbee2mqtt", "zigbee2mqtt_upstairs"])
    send(t, "bridge/devices", [z2m_device(SENSOR, "S")])
    assert not t.lists_ready.is_set()
    send(t, "bridge/devices", [], base="zigbee2mqtt_upstairs")
    assert t.lists_ready.is_set()
    send(t, "bridge/devices", [z2m_device(SENSOR, "S")], base="zigbee2mqtt_upstairs")
    assert t.data["devices"][SENSOR]["instance"] == "zigbee2mqtt_upstairs"
    assert [e["detail"] for e in events_of(t, "moved")] == ["From zigbee2mqtt"]
    # It moved, so the old network's next list must not mark it removed.
    send(t, "bridge/devices", [])
    assert t.data["devices"][SENSOR]["status"] == "active"


def test_legacy_interview_flags(tracker):
    send(
        tracker,
        "bridge/devices",
        [
            {"ieee_address": SENSOR, "friendly_name": "S", "interview_completed": False},
            {"ieee_address": PLUG, "friendly_name": "P", "interviewing": True},
        ],
    )
    assert tracker.data["devices"][SENSOR]["interview_state"] == "FAILED"
    assert tracker.data["devices"][PLUG]["interview_state"] == "IN_PROGRESS"


def test_bad_payloads_are_ignored(tracker):
    send(tracker, "bridge/devices", "not json")
    send(tracker, "bridge/devices", {"not": "a list"})
    send(tracker, "bridge/devices", [{"friendly_name": "no ieee"}])
    assert tracker.data["devices"] == {}


# ------------------------------------------------------------------ bridge/event


def test_join_leave_and_interview_events_notify(tracker):
    notified = []
    tracker.on_event = notified.append
    send(tracker, "bridge/event", {"type": "device_joined", "data": {"ieee_address": SENSOR, "friendly_name": SENSOR}})
    send(
        tracker,
        "bridge/event",
        {
            "type": "device_interview",
            "data": {
                "ieee_address": SENSOR,
                "status": "successful",
                "definition": {"model": "FK-1", "vendor": "FakeCo", "exposes": [{"property": "humidity"}]},
            },
        },
    )
    send(tracker, "bridge/event", {"type": "device_interview", "data": {"ieee_address": PLUG, "status": "failed"}})
    send(tracker, "bridge/event", {"type": "device_leave", "data": {"ieee_address": SENSOR}})
    send(tracker, "bridge/event", {"type": "device_announce", "data": {"ieee_address": SENSOR}})
    send(tracker, "bridge/event", {"type": "something_else", "data": {"ieee_address": SENSOR}})

    assert [e["kind"] for e in events_of(tracker)] == ["joined", "interview successful", "interview failed", "left"]
    assert [e["kind"] for e in notified] == ["joined", "interview failed", "left"]
    rec = tracker.data["devices"][SENSOR]
    assert rec["model"] == "FK-1"
    assert rec["features"] == ["humidity"]
    assert events_of(tracker, "interview successful")[0]["detail"] == "FakeCo FK-1"


def test_rejoin_during_targeted_pairing(tracker):
    tracker.pairing_sessions["zigbee2mqtt"] = {"target": SENSOR, "active": True, "joined": [], "via_name": "Hall plug"}
    send(tracker, "bridge/event", {"type": "device_joined", "data": {"ieee_address": SENSOR}})
    session = tracker.pairing_sessions["zigbee2mqtt"]
    assert session["rejoined"]
    assert session["joined"] == [SENSOR]
    assert events_of(tracker, "re-paired")[0]["detail"] == "Rejoined while pairing was open only through Hall plug"


# ------------------------------------------------------------------ availability


def test_availability_outages(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall sensor")])
    send(tracker, "Hall sensor/availability", "online")
    rec = tracker.data["devices"][SENSOR]
    assert rec["availability"] == "online"
    assert events_of(tracker) == []  # unknown -> online is not news

    clock.advance(hours=1)
    went_down = clock.iso()
    send(tracker, "Hall sensor/availability", '{"state": "offline"}')
    assert rec["availability"] == "offline"
    assert rec["availability_since"] == went_down
    assert rec["outages"] == [{"start": went_down, "end": None}]

    send(tracker, "Hall sensor/availability", "offline")  # repeat: no new outage
    clock.advance(minutes=30)
    send(tracker, "Hall sensor/availability", "online")
    assert rec["outages"] == [{"start": went_down, "end": clock.iso()}]
    assert [e["kind"] for e in events_of(tracker)] == ["offline", "online"]


def test_availability_ignores_unknown_devices_and_states(tracker):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Hall sensor")])
    send(tracker, "Nobody/availability", "offline")
    send(tracker, "Hall sensor/availability", "maybe")
    send(tracker, "Hall sensor/availability", "{broken")
    assert tracker.data["devices"][SENSOR]["availability"] is None


def test_outages_are_capped(tracker, clock, monkeypatch):
    import tracker_intake as tracker_module

    monkeypatch.setattr(tracker_module, "MAX_OUTAGES", 3)
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "S")])
    for _ in range(5):
        clock.advance(60)
        send(tracker, "S/availability", "offline")
        clock.advance(60)
        send(tracker, "S/availability", "online")
    assert len(tracker.data["devices"][SENSOR]["outages"]) == 3


# ------------------------------------------------------------------ device state


def test_state_updates_readings_metrics_and_battery(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "S")])
    send(tracker, "S", {"linkquality": 120, "battery": 80, "battery_low": False, "temperature": 20.5})
    rec = tracker.data["devices"][SENSOR]
    assert rec["lqi"] == 120
    assert rec["battery"] == 80
    assert rec["battery_low"] is False
    assert rec["last_seen"] == clock.iso()
    assert rec["readings"]["temperature"] == {"value": 20.5, "changed_at": clock.iso(), "reports": 0}
    series = tracker.metrics.series[SENSOR]
    assert series["msg"][0][1] == 1
    assert series["lqi"][0][1:] == [120.0, 1]

    clock.advance(minutes=10)
    send(tracker, "S", {"temperature": 20.5})
    assert rec["readings"]["temperature"]["reports"] == 1
    send(tracker, "S", {"temperature": 21})
    assert rec["readings"]["temperature"] == {"value": 21, "changed_at": clock.iso(), "reports": 0}


def test_padded_friendly_name_gets_its_messages(tracker, clock):
    # Zigbee2MQTT keeps a leading or trailing space in the topic, so the lookup must too.
    for padded in ("Kitchen temp ", " Kitchen temp"):
        send(tracker, "bridge/devices", [z2m_device(SENSOR, padded)])
        clock.advance(60)
        send(tracker, padded, {"temperature": 21.5, "battery": 90, "linkquality": 120})
        rec = tracker.data["devices"][SENSOR]
        assert rec["last_seen"] == clock.iso()
        assert rec["battery"] == 90
        assert rec["lqi"] == 120
        assert rec["readings"]["temperature"]["value"] == 21.5
        send(tracker, f"{padded}/availability", "offline")
        assert rec["availability"] == "offline"
        send(tracker, f"{padded}/availability", "online")
        assert rec["availability"] == "online"


def test_padded_friendly_name_is_stored_trimmed(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Kitchen temp ")])
    clock.advance(60)
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Kitchen temp ")])
    assert tracker.data["devices"][SENSOR]["friendly_name"] == "Kitchen temp"
    assert events_of(tracker, "renamed") == []


def test_trimmed_topic_does_not_match_padded_name(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Kitchen temp ")])
    clock.advance(60)
    send(tracker, "Kitchen temp", {"temperature": 21.5, "battery": 90})
    send(tracker, "Kitchen temp/availability", "offline")
    rec = tracker.data["devices"][SENSOR]
    assert rec["battery"] is None
    assert "temperature" not in rec["readings"]
    assert rec["availability"] is None


def _aqara_contact(exposes=None) -> dict:
    """An Aqara door sensor: its chip temperature is exposed as device_temperature, not temperature."""
    props = exposes or ("contact", "battery", "device_temperature", "voltage", "linkquality")
    definition = {"model": "MCCGQ11LM", "vendor": "Aqara", "exposes": [{"property": p} for p in props]}
    return z2m_device(SENSOR, "Back door", definition=definition)


def test_stale_cached_key_is_not_a_reading(make_tracker, clock):
    # Zigbee2MQTT resends an old cached "temperature" with every message; only device_temperature is live.
    tracker = make_tracker(options={"frozen_alert_hours": 24})
    send(tracker, "bridge/devices", [_aqara_contact()])
    for tick in range(4 * 24):
        send(tracker, "Back door", {"contact": True, "device_temperature": 15 + tick % 6, "temperature": 21})
        clock.advance(1800)
    rec = tracker.data["devices"][SENSOR]
    assert "temperature" not in rec["readings"]
    assert "temperature" not in rec["stuck_watch"]
    issues, _ = tracker.evaluate_health()
    assert [i for i in issues if i["ieee"] == SENSOR and i["kind"] in ("frozen", "stuck_measurement")] == []


def test_reading_already_recorded_goes_when_no_longer_exposed(tracker, clock):
    send(tracker, "bridge/devices", [_aqara_contact(("temperature", "device_temperature"))])
    send(tracker, "Back door", {"temperature": 21, "device_temperature": 17})
    rec = tracker.data["devices"][SENSOR]
    assert rec["readings"]["temperature"]["value"] == 21
    assert "temperature" in rec["stuck_watch"]
    send(tracker, "bridge/devices", [_aqara_contact()])
    clock.advance(60)
    send(tracker, "Back door", {"temperature": 21, "device_temperature": 17})
    assert "temperature" not in rec["readings"]
    assert "temperature" not in rec["stuck_watch"]


def test_nested_exposed_key_is_a_reading(tracker):
    climate = {"type": "climate", "features": [{"property": "local_temperature"}]}
    definition = {"model": "TRV-1", "vendor": "FakeCo", "exposes": [climate]}
    send(tracker, "bridge/devices", [z2m_device(PLUG, "Hall radiator", "Router", definition=definition)])
    send(tracker, "Hall radiator", {"local_temperature": 19.5})
    assert tracker.data["devices"][PLUG]["readings"]["local_temperature"]["value"] == 19.5


def test_device_without_exposes_keeps_every_reading(tracker):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "Back door", definition={"model": "X", "exposes": []})])
    send(tracker, "Back door", {"temperature": 21, "humidity": 40})
    rec = tracker.data["devices"][SENSOR]
    assert rec["readings"]["temperature"]["value"] == 21
    assert rec["readings"]["humidity"]["value"] == 40


def test_state_last_seen_from_payload(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "S")])
    later_ms = int((clock.now + 120) * 1000)
    send(tracker, "S", {"last_seen": later_ms})
    clock.advance(120)
    assert tracker.data["devices"][SENSOR]["last_seen"] == clock.iso()


def test_battery_jump_records_replacement(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "S")])
    send(tracker, "S", {"battery": 20})
    clock.advance(days=1)
    send(tracker, "S", {"battery": 100})
    replacements = tracker.data["devices"][SENSOR]["battery_info"]["replacements"]
    assert [(r["date"], r["source"]) for r in replacements] == [(clock.iso()[:10], "Detected")]
    assert events_of(tracker, "battery replaced")[0]["detail"].endswith("Battery went from 20% to 100% (detected)")


def _jump(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "S")])
    send(tracker, "S", {"battery": 20})
    clock.advance(days=1)
    send(tracker, "S", {"battery": 100})
    return tracker.data["devices"][SENSOR].get("battery_info") or {}


def test_battery_jump_ignored_when_detection_off(make_tracker, clock):
    tracker = make_tracker(options={"battery_auto_detect": False})
    info = _jump(tracker, clock)
    assert not info.get("replacements")
    assert "pending" not in info
    assert events_of(tracker, "battery replaced") == []


def test_battery_jump_ignored_for_unreliable_device(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "S")])
    assert tracker.set_battery_unreliable(SENSOR, True)
    assert tracker.battery_unreliable(SENSOR)
    info = _jump(tracker, clock)
    assert not info.get("replacements")
    assert tracker.battery_summary(tracker.data["devices"][SENSOR])["unreliable"] is True
    assert tracker.set_battery_unreliable(SENSOR, False)
    assert not tracker.battery_unreliable(SENSOR)
    assert not tracker.set_battery_unreliable(SENSOR, "yes")


def test_battery_jump_waits_for_confirmation(make_tracker, clock):
    tracker = make_tracker(options={"battery_confirm_detected": True})
    info = _jump(tracker, clock)
    assert not info.get("replacements")
    assert info["pending"] == {"date": clock.iso()[:10], "note": "Battery went from 20% to 100%"}
    assert len(events_of(tracker, "battery change suggested")) == 1
    assert tracker.battery_summary(tracker.data["devices"][SENSOR])["pending"]["date"] == clock.iso()[:10]
    assert tracker.resolve_battery_pending(SENSOR, True)
    assert [(r["date"], r["source"]) for r in info["replacements"]] == [(clock.iso()[:10], "Detected")]
    assert "pending" not in info
    assert not tracker.resolve_battery_pending(SENSOR, True)


def test_battery_jump_dismissed(make_tracker, clock):
    tracker = make_tracker(options={"battery_confirm_detected": True})
    info = _jump(tracker, clock)
    assert tracker.resolve_battery_pending(SENSOR, False)
    assert "pending" not in info
    assert not info.get("replacements")


def test_marking_replaced_answers_pending(make_tracker, clock):
    tracker = make_tracker(options={"battery_confirm_detected": True})
    info = _jump(tracker, clock)
    tracker.add_battery_replacement(SENSOR, clock.iso()[:10], "Zigbee Tracker")
    assert "pending" not in info
    assert [r["source"] for r in info["replacements"]] == ["Zigbee Tracker"]


def test_unreliable_battery_has_no_estimate(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "S")])
    for level in (100, 90, 80, 70, 60, 50, 40):
        send(tracker, "S", {"battery": level})
        clock.advance(days=3)
    assert tracker.metrics.summary(SENSOR, clock.now).get("battery_estimate_days") is not None
    tracker.set_battery_unreliable(SENSOR, True)
    summary = tracker.metrics.summary(SENSOR, clock.now)
    assert "battery_estimate_days" not in summary
    assert "battery_drain" not in summary
    assert summary["battery_spark"]


def test_firmware_update_events(tracker):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "S")])
    send(tracker, "S", {"update": {"state": "available", "installed_version": 1, "latest_version": 2}})
    send(tracker, "S", {"update": {"state": "updating", "installed_version": 1, "latest_version": 2, "progress": 50}})
    assert tracker.data["devices"][SENSOR]["update"]["progress"] == 50
    send(tracker, "S", {"update": {"state": "idle", "installed_version": 2, "latest_version": 2}})
    assert [e["kind"] for e in events_of(tracker)] == ["update available", "firmware updated"]
    assert events_of(tracker, "firmware updated")[0]["detail"] == "Now on 2"


def test_non_json_state_only_touches_last_seen(tracker, clock):
    send(tracker, "bridge/devices", [z2m_device(SENSOR, "S")])
    send(tracker, "S", "ON")
    assert tracker.data["devices"][SENSOR]["last_seen"] == clock.iso()
    assert SENSOR not in tracker.metrics.series


# ------------------------------------------------------------------ bindings


def with_bindings(device: dict, *targets: tuple[str, str]) -> dict:
    """targets: (cluster, ieee_or_group) pairs on endpoint 1."""
    bindings = []
    for cluster, target in targets:
        if target.startswith("group:"):
            bindings.append({"cluster": cluster, "target": {"type": "group", "id": int(target[6:])}})
        else:
            bindings.append({"cluster": cluster, "target": {"type": "endpoint", "ieee_address": target, "endpoint": 1}})
    device["endpoints"] = {"1": {"bindings": bindings}}
    return device


def bound_list(*targets):
    return [coordinator(), z2m_device(PLUG, "Lamp", "Router"), with_bindings(z2m_device(SENSOR, "Switch"), *targets)]


def test_bindings_baseline_then_loss(tracker, clock):
    send(tracker, "bridge/groups", [{"id": 5, "friendly_name": "Downstairs"}])
    send(tracker, "bridge/devices", bound_list(("genOnOff", PLUG), ("genPowerCfg", COORD), ("genLevelCtrl", "group:5")))
    rec = tracker.data["devices"][SENSOR]
    assert [b["key"] for b in rec["bindings"]] == [
        "1:genLevelCtrl>group:5",
        f"1:genOnOff>{PLUG}/1",
        f"1:genPowerCfg>{COORD}/1",
    ]
    assert events_of(tracker) == []

    clock.advance(minutes=1)
    send(tracker, "bridge/devices", bound_list(("genLevelCtrl", "group:5")))
    lost = rec["lost_bindings"]
    assert [(b["label"], b["coordinator"], b["lost_at"]) for b in lost] == [
        ("genOnOff → Lamp", False, clock.iso()),
        ("genPowerCfg → Coordinator", True, clock.iso()),
    ]
    assert events_of(tracker, "binding removed")[0]["detail"] == "genOnOff → Lamp; genPowerCfg → Coordinator"
    assert tracker.binding_label("zigbee2mqtt", {"cluster": "genScenes", "target": "group:5"}) == (
        "genScenes → group Downstairs"
    )


def test_lost_binding_restored(tracker, clock):
    send(tracker, "bridge/devices", bound_list(("genOnOff", PLUG)))
    send(tracker, "bridge/devices", bound_list())
    assert len(tracker.data["devices"][SENSOR]["lost_bindings"]) == 1
    send(tracker, "bridge/devices", bound_list(("genOnOff", PLUG)))
    assert tracker.data["devices"][SENSOR]["lost_bindings"] == []
    assert [e["kind"] for e in events_of(tracker)] == ["binding removed", "binding restored"]


def binding_kinds(tracker) -> list[str]:
    return [e["kind"] for e in events_of(tracker) if e["kind"].startswith("binding")]


def moved_list(*targets):
    """Same devices as bound_list, but with the coordinator at its new address."""
    return [
        coordinator(COORD_NEW),
        z2m_device(PLUG, "Lamp", "Router"),
        with_bindings(z2m_device(SENSOR, "Switch"), *targets),
    ]


def test_coordinator_address_change_then_reconfigure(tracker):
    send(tracker, "bridge/devices", bound_list(("genOnOff", COORD)))
    send(tracker, "bridge/devices", moved_list())
    rec = tracker.data["devices"][SENSOR]
    assert [b["coordinator"] for b in rec["lost_bindings"]] == [True]
    send(tracker, "bridge/devices", moved_list(("genOnOff", COORD_NEW)))
    assert rec["lost_bindings"] == []
    assert binding_kinds(tracker) == ["binding removed", "binding restored"]
    assert events_of(tracker, "binding restored")[0]["detail"] == "genOnOff → Coordinator"


def test_already_stuck_coordinator_binding_is_cleared(tracker):
    send(tracker, "bridge/devices", moved_list(("genOnOff", COORD_NEW)))
    rec = tracker.data["devices"][SENSOR]
    rec["lost_bindings"] = [
        {
            "key": f"1:genOnOff>{COORD}/1",
            "ep": "1",
            "cluster": "genOnOff",
            "target": f"{COORD}/1",
            "label": "genOnOff → Coordinator",
            "coordinator": True,
            "lost_at": "2026-01-01T00:00:00+00:00",
        }
    ]
    revision = tracker.revision
    send(tracker, "bridge/devices", moved_list(("genOnOff", COORD_NEW)))
    assert rec["lost_bindings"] == []
    assert [e["detail"] for e in events_of(tracker, "binding restored")] == ["genOnOff → Coordinator"]
    assert tracker.revision > revision


def test_coordinator_binding_on_other_cluster_stays_lost(tracker):
    send(tracker, "bridge/devices", bound_list(("genPowerCfg", COORD)))
    send(tracker, "bridge/devices", moved_list())
    send(tracker, "bridge/devices", moved_list(("genOnOff", COORD_NEW)))
    rec = tracker.data["devices"][SENSOR]
    assert [b["cluster"] for b in rec["lost_bindings"]] == ["genPowerCfg"]
    assert binding_kinds(tracker) == ["binding removed", "binding added"]


def test_device_binding_not_cleared_by_other_device(tracker):
    devices = [coordinator(), z2m_device(PLUG, "Lamp", "Router"), z2m_device(ROUTER_A, "Fan", "Router")]
    send(tracker, "bridge/devices", [*devices, with_bindings(z2m_device(SENSOR, "Switch"), ("genOnOff", PLUG))])
    send(tracker, "bridge/devices", [*devices, with_bindings(z2m_device(SENSOR, "Switch"))])
    send(tracker, "bridge/devices", [*devices, with_bindings(z2m_device(SENSOR, "Switch"), ("genOnOff", ROUTER_A))])
    rec = tracker.data["devices"][SENSOR]
    assert [b["label"] for b in rec["lost_bindings"]] == ["genOnOff → Lamp"]
    assert [e["kind"] for e in events_of(tracker)] == ["binding removed", "binding added"]


def test_new_binding_is_just_added(tracker):
    send(tracker, "bridge/devices", bound_list())
    send(tracker, "bridge/devices", bound_list(("genOnOff", PLUG)))
    assert [e["kind"] for e in events_of(tracker)] == ["binding added"]


def test_unbind_requested_through_z2m_is_not_lost(tracker, clock):
    send(tracker, "bridge/devices", bound_list(("genOnOff", PLUG)))
    send(tracker, "bridge/response/device/unbind", {"status": "ok", "data": {"from": "Switch/1", "to": "Lamp"}})
    clock.advance(60)
    send(tracker, "bridge/devices", bound_list())
    assert tracker.data["devices"][SENSOR]["lost_bindings"] == []
    assert [e["kind"] for e in events_of(tracker)] == ["unbound"]


def test_unbind_long_ago_counts_as_loss(tracker, clock):
    send(tracker, "bridge/devices", bound_list(("genOnOff", PLUG)))
    send(tracker, "bridge/response/device/unbind", {"status": "ok", "data": {"from": "Switch"}})
    clock.advance(minutes=4)
    send(tracker, "bridge/devices", bound_list())
    assert len(tracker.data["devices"][SENSOR]["lost_bindings"]) == 1


def test_bindings_ignored_without_endpoint_data_or_interview(tracker):
    send(tracker, "bridge/devices", bound_list(("genOnOff", PLUG)))
    plain = [coordinator(), z2m_device(PLUG, "Lamp", "Router"), z2m_device(SENSOR, "Switch")]
    send(tracker, "bridge/devices", plain)
    rec = tracker.data["devices"][SENSOR]
    assert len(rec["bindings"]) == 1
    assert rec["lost_bindings"] == []


def test_acknowledge_bindings(tracker, clock):
    send(tracker, "bridge/devices", bound_list(("genOnOff", PLUG)))
    send(tracker, "bridge/devices", bound_list())
    assert tracker.acknowledge_bindings(SENSOR)
    assert tracker.data["devices"][SENSOR]["lost_bindings"] == []
    assert events_of(tracker, "binding change accepted")[0]["detail"] == "1 lost binding(s) dismissed"
    assert not tracker.acknowledge_bindings("0xmissing")
