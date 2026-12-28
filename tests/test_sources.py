"""The source registry: one description of every network Shepherd reads."""

from __future__ import annotations

import sources


def test_stack_of_maps_base_topics_to_z2m():
    assert sources.stack_of("zigbee2mqtt") == "z2m"
    assert sources.stack_of("zigbee2mqtt_garden") == "z2m"
    assert sources.stack_of("zha") == "zha"
    assert sources.stack_of("matter") == "matter"


def test_labels_match_existing_text():
    assert sources.label("zigbee2mqtt") == "Main"
    assert sources.label("zigbee2mqtt_upstairs_hall") == "Upstairs hall"
    assert sources.label("zha") == "ZHA"
    assert sources.label("matter") == "Matter"
    assert sources.list_label("zigbee2mqtt_x") == "Z2M"
    assert sources.list_label("zha") == "ZHA"
    assert sources.list_label("matter") == "Matter"


def test_via_ha_and_protocol():
    assert sources.via_ha("zha") and sources.via_ha("matter")
    assert not sources.via_ha("zigbee2mqtt")
    assert sources.protocol_of("zigbee2mqtt_x") == "zigbee"
    assert sources.protocol_of("zha") == "zigbee"
    assert sources.protocol_of("matter") == "matter"


def test_usable_checks_is_union_of_enabled_sources():
    checks = [("silent", "", "", False), ("offline", "", "", False)]
    assert [c[0] for c in sources.usable_checks(checks, {"zha"})] == ["offline"]
    assert [c[0] for c in sources.usable_checks(checks, {"zha", "z2m"})] == ["silent", "offline"]


def test_ha_instances():
    assert set(sources.HA_INSTANCES) == {"zha", "matter", "wifi", "zwave", "bluetooth", "hue", "deconz", "picked"}
    assert sources.label("wifi") == "Wi-Fi" and sources.protocol_of("wifi") == "wifi"
    assert "update" not in sources.WIFI_UNUSED_CHECKS and "silent" in sources.WIFI_UNUSED_CHECKS


def test_zha_unused_checks_still_importable_from_zha():
    from zha import ZHA_UNUSED_CHECKS

    assert ZHA_UNUSED_CHECKS is sources.REGISTRY["zha"].unused_checks


def test_reboots_check_only_with_wifi():
    checks = [("reboots", "", "", False), ("offline", "", "", False)]
    for enabled in ({"z2m"}, {"zha"}, {"matter"}, {"z2m", "zha", "matter"}):
        assert [c[0] for c in sources.usable_checks(checks, enabled)] == ["offline"]
    assert [c[0] for c in sources.usable_checks(checks, {"z2m", "wifi"})] == ["reboots", "offline"]
