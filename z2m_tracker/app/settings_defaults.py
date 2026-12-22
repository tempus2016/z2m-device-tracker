"""The default of each setting, for the Settings page's "Changed" marks and reset buttons.

The defaults themselves live in one place, app_options.DEFAULT_OPTIONS (which takes outbound.DEFAULTS in).
This only picks the ones the page may offer to go back to, so the page never keeps its own copy.
"""

from __future__ import annotations

from typing import Any

import outbound

# Settings with no default worth going back to: the user's own notify targets, addresses and lists.
# Empty is "not set up yet", not a choice that was changed. The secrets never reach the page at all.
NO_DEFAULT = frozenset(
    {
        "notify_service",
        "escalate_service",
        "wifi_channels",
        "energy_price",
        "ntfy_topic",
        "telegram_chat_id",
        "saved_views",
    }
) | frozenset(outbound.SECRETS)


def shown(defaults: dict, setting_keys: Any) -> dict:
    """The default of every setting in `setting_keys` that has one to go back to. Lists are copies."""
    out = {}
    for key in setting_keys:
        if key in NO_DEFAULT or key not in defaults:
            continue
        value = defaults[key]
        out[key] = list(value) if isinstance(value, list) else value
    return out
