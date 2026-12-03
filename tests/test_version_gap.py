"""When the integration raises its "versions differ" repair (pure rule in const.py)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "z2m_const_ver", Path(__file__).parent.parent / "custom_components" / "z2m_tracker" / "const.py"
)
const = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(const)


@pytest.mark.parametrize(
    ("app", "integration", "gap"),
    [
        ("2.8.0", "2.8.0", None),
        ("2.7.0", "2.7.1", None),
        ("2.7.9", "2.7.1", None),
        ("2.8.0", "2.7.1", "app_newer"),
        ("3.0.0", "2.9.4", "app_newer"),
        ("2.7.1", "2.8.0", "integration_newer"),
        ("2.10.0", "2.9.0", "app_newer"),
        ("2.8.0-beta.1", "2.8.0", None),
        ("v2.8.0", "2.7.0", "app_newer"),
        (None, "2.8.0", None),
        ("", "2.8.0", None),
        ("dev", "2.8.0", None),
    ],
)
def test_version_gap(app, integration, gap):
    assert const.version_gap(app, integration) == gap
