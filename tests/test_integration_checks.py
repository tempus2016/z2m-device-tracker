"""The integration's mute service offers every per-device check the app can raise (read from source:
Home Assistant isn't installed for the tests)."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent / "custom_components" / "z2m_tracker"


def _device_checks() -> list[str]:
    tree = ast.parse((ROOT / "services.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "DEVICE_CHECKS" for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("DEVICE_CHECKS not found")


def _selector_options() -> list[str]:
    services = yaml.safe_load((ROOT / "services.yaml").read_text())
    for service in services.values():
        for field in (service.get("fields") or {}).values():
            select = (field.get("selector") or {}).get("select") or {}
            if select.get("translation_key") == "check":
                return select["options"]
    raise AssertionError("check selector not found")


def test_wifi_reboots_check_can_be_muted():
    assert "reboots" in _device_checks()


def test_selector_and_labels_match_device_checks():
    checks = _device_checks()
    assert _selector_options() == checks
    for name in ("strings.json", "translations/en.json"):
        labels = json.loads((ROOT / name).read_text())["selector"]["check"]["options"]
        assert set(labels) == set(checks), name
