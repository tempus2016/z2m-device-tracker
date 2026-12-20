"""Likely causes of a daily network-wide signal dip (the signal_dip check).

The check knows when the network dips and which devices dip with it. This module looks at what
those devices have in common and offers causes, most likely first. It never claims certainty:
a shared router or area is a pointer to where to look, not proof.

Causes, in the order they are returned:
  router   at least 60 % of the dipping devices route through the same router
  area     at least 60 % of the dipping devices are in the same Home Assistant area
  wifi     the Zigbee channel overlaps a Wi-Fi channel the user listed: a contributing factor,
           and the lead cause only when neither router nor area stands out
  nothing  none of the above
  time     always last: a neutral note of when it happens and for how long
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

import channels

SHARE = 0.6  # share of the dipping devices that must have the router or area in common
MIN_SHARED = 2  # ...and at least this many of them: one device shares nothing with anyone
LIKELY_SHARE = 0.8  # "likely" needs this share
LIKELY_MIN = 3  # ...of at least this many devices; anything less is "possibly"


def _confidence(shared: int, total: int) -> str:
    return "likely" if shared >= LIKELY_MIN and shared >= LIKELY_SHARE * total else "possibly"


def _most_common(values: Iterable[str | None]) -> tuple[str | None, int]:
    counts = Counter(v for v in values if v)
    if not counts:
        return None, 0
    # Ties go to the name that sorts first, so the answer doesn't change between runs.
    value, count = min(counts.items(), key=lambda item: (-item[1], item[0]))
    return value, count


def _hhmm(hour: int) -> str:
    return f"{hour % 24:02d}:00"


def causes(
    dip: dict,
    devices: list[dict],
    zigbee_channel: int | None = None,
    wifi_channels: Iterable[int] = (),
) -> list[dict]:
    """Likely causes of one dip, most likely first.

    dip: {"start": first hour of day, "hours": length in hours}.
    devices: the devices that dip, each {"ieee", "name", "parent": router IEEE or None (None too
        when it talks straight to the coordinator), "parent_name", "area": name or None}.
    zigbee_channel, wifi_channels: the network's channel and the Wi-Fi channels in use.

    Each cause: {"kind", "confidence": "likely" | "possibly" | "none", "msg": text key,
    "params", "text": English}. "none" marks the two entries that name no cause.
    """
    total = len(devices)
    out: list[dict] = []

    found = []
    parent, count = _most_common(d.get("parent") for d in devices)
    if parent and count >= MIN_SHARED and count >= SHARE * total:
        name = next((d.get("parent_name") for d in devices if d.get("parent") == parent and d.get("parent_name")), None)
        found.append(("router", count, {"name": name or parent, "ieee": parent}))
    area, count = _most_common(d.get("area") for d in devices)
    if area and count >= MIN_SHARED and count >= SHARE * total:
        found.append(("area", count, {"name": area}))
    # The larger share leads; a tie goes to the router, the narrower of the two.
    found.sort(key=lambda item: -item[1])
    for kind, count, params in found:
        confidence = _confidence(count, total)
        whole = count == total
        params = {**params, "k": count, "n": total}
        if kind == "router":
            lead = f"{'Likely cause:' if confidence == 'likely' else 'Possibly'} {params['name']} or something near it."
            proof = (
                f"All {total} devices that dip route through it."
                if whole
                else f"{count} of the {total} devices that dip route through it."
            )
        else:
            lead = f"{'Likely cause:' if confidence == 'likely' else 'Possibly'} something in {params['name']}."
            proof = (
                f"All {total} devices that dip are in that area."
                if whole
                else f"{count} of the {total} devices that dip are in that area."
            )
        out.append(
            {
                "kind": kind,
                "confidence": confidence,
                "msg": f"{kind}_{confidence}{'_all' if whole else ''}",
                "params": params,
                "text": f"{lead} {proof}",
            }
        )

    hit = channels.overlapping(zigbee_channel, wifi_channels) if zigbee_channel else []
    if hit:
        params = {"channel": zigbee_channel, "wifi": hit[0]}
        if out:
            msg = "wifi_also"
            text = f"Zigbee channel {zigbee_channel} also overlaps your Wi-Fi channel {hit[0]}, which may add to it."
        else:
            msg = "wifi_only"
            text = (
                f"Possibly Wi-Fi: Zigbee channel {zigbee_channel} overlaps your Wi-Fi channel {hit[0]}, "
                "and the devices that dip share no single router or area."
            )
        out.append({"kind": "wifi", "confidence": "possibly", "msg": msg, "params": params, "text": text})

    if not out:
        out.append(
            {
                "kind": "nothing",
                "confidence": "none",
                "msg": "nothing",
                "params": {},
                "text": (
                    "Nothing stands out as the cause: the devices that dip share no single router or area, "
                    "and no Wi-Fi channel you listed overlaps the Zigbee channel."
                ),
            }
        )

    hours = int(dip.get("hours") or 1)
    params = {"start": _hhmm(dip["start"]), "end": _hhmm(dip["start"] + hours), "n": hours}
    out.append(
        {
            "kind": "time",
            "confidence": "none",
            "msg": "time",
            "params": params,
            "text": (
                f"It happens from {params['start']} to {params['end']}, about {hours} hour{'' if hours == 1 else 's'}. "
                "The same time every day points at something that runs on a schedule or a routine."
            ),
        }
    )
    return out
