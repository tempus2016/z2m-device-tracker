"""Zigbee2MQTT errors are shown as a sentence that says what to do."""

from __future__ import annotations

import pytest
from tracker_base import friendly_z2m_error


@pytest.mark.parametrize(
    ("raw", "starts"),
    [
        ("Device 'Hall plug' does not support OTA updates", "This device can't be updated"),
        ("Update or check for update already in progress for 'Hall plug'", "An update or a check was already running"),
        (
            "Update of 'Hall sensor' failed (Device didn't respond to OTA request)",
            "The device didn't answer the update",
        ),
        (
            "Failed to check if update available for 'Hall plug' (No image currently available)",
            "Zigbee2MQTT has no update",
        ),
        (
            "Update of 'Hall plug' failed (Timeout: device did not finish the download)",
            "The update started but did not finish",
        ),
        ("Update did not finish", "The update started but did not finish"),
        ("Timeout - 0x1234 - 1 - 25 - 0 - 11 after 10000ms", "The device didn't respond"),
        ("No response", "The device didn't respond"),
        ("Device '0x1' not found", "Zigbee2MQTT doesn't know this device"),
        ("Data request failed with error: 'MAC_NO_ACK' (233)", "The message couldn't be delivered"),
    ],
)
def test_known_errors_become_advice(raw, starts):
    assert friendly_z2m_error(raw).startswith(starts)


def test_unknown_error_is_kept():
    assert friendly_z2m_error("Something new went wrong") == "Something new went wrong"


def test_empty_error_has_a_fallback():
    assert friendly_z2m_error(None) == "Zigbee2MQTT reported an error."


def test_long_error_is_cut():
    assert len(friendly_z2m_error("x" * 900)) == 300
