"""Broken automations in Home Assistant: the kept result, its Health problem and the ignored ones.

Part of the Tracker class (tracker.py), split out by area.
"""

from __future__ import annotations

import automation_refs

AUTOMATION_KIND = automation_refs.KIND
# References listed per automation; the rest are only counted.
MAX_REFS = 10
AUTOMATION_ISSUE_KEY = f"{AUTOMATION_KIND}:home_assistant"


class AutomationsMixin:
    """Broken automations in Home Assistant: the kept result, its Health problem and the ignored ones."""

    def _automation_state(self) -> dict:
        return automation_refs.clean(self.data.get("automation_check"))

    def set_automation_read(self, read: dict, now: float) -> int:
        """Judge a new read of Home Assistant's automations. Returns how many references wait for a second read."""
        with self.lock:
            ieees = {device_id: ieee for ieee, device_id in self.ha_device_ids.items()}
            for ids in self.ha_source_ids.values():
                ieees.update(ids)
            for ieee, entities in self.ha_entities.items():
                ieees.update(dict.fromkeys(entities.values(), ieee))
            before = self._automation_state()
        # Outside the lock: with hundreds of automations this takes a moment.
        after = automation_refs.check(before, read, ieees, now)
        with self.lock:
            self.data["automation_check"] = after
            self._changed(structural=True)
        self._health_changed()
        return len(after["pending"])

    def _automation_ignored(self) -> set[str]:
        """Entity ids of the automations hidden with dismiss_advice."""
        return {ident for _, _, _, ident in self._hidden_by_key(AUTOMATION_KIND)}

    def _is_broken_automation(self, key: str) -> bool:
        kind, _, entity_id = key.partition(":")
        return kind == AUTOMATION_KIND and any(i["entity_id"] == entity_id for i in self._automation_state()["items"])

    def broken_automations(self) -> dict | None:
        """The card on Upkeep > Maintenance. "at" is None until Home Assistant has been read once; the
        whole answer is None when there is no Home Assistant to read (and in the demo home)."""
        if not self.reads_automations:
            return None
        state = self._automation_state()
        ignored = self._automation_ignored()
        items = [
            {**i, "refs": i["refs"][:MAX_REFS], "more": max(0, len(i["refs"]) - MAX_REFS)}
            for i in state["items"]
            if i["entity_id"] not in ignored
        ]
        return {
            "at": state["at"],
            "items": items,
            "ignored": len(state["items"]) - len(items),
            "waiting": len(state["pending"]),
        }

    def hidden_automations(self) -> list[dict]:
        """The ignored ones for Settings > Ignored alerts, like hidden_ghost_routers."""
        with self.lock:
            names = {i["entity_id"]: i["name"] for i in self._automation_state()["items"]}
            return [
                {
                    "ieee": entity_id,
                    "name": names.get(entity_id) or entity_id,
                    "kind": AUTOMATION_KIND,
                    "until": until,
                    "key": key,
                }
                for key, until, _, entity_id in self._hidden_by_key(AUTOMATION_KIND)
            ]

    def _automation_issues(self) -> list[dict]:
        """One problem for Home Assistant as a whole. Automations that are turned off don't count."""
        if AUTOMATION_KIND in set(self.options.get("disabled_checks") or []):
            return []
        view = self.broken_automations()
        broken = [i for i in view["items"] if not i.get("off")] if view else []
        if not broken:
            return []
        n, first = len(broken), broken[0]["name"]
        more = f" and {n - 1} more point" if n > 1 else " points"
        return [
            {
                "key": AUTOMATION_ISSUE_KEY,
                "kind": AUTOMATION_KIND,
                "label": "Broken automations",
                "severity": "info",
                "ieee": "network:home_assistant",
                "title": "Broken automations",
                "detail": f"{first}{more} at a device or entity that is gone from Home Assistant or disabled. "
                "Review on Upkeep → Maintenance.",
                "msg": AUTOMATION_KIND,
                "params": {"n": n, "name": first, "more": n - 1},
                "name": "Home Assistant",
                "instance": None,
            }
        ]
