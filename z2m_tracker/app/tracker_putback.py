"""Putting everything back on a device that was paired again: name, options, groups, bindings and settings.

Pairing starts with a device that forgot everything, and Zigbee2MQTT drops a device that leaves from its groups and
its configuration. What a device had is kept here the moment it leaves. When the same device comes back, the page
offers what is still missing. A device that lost its memory without leaving (a reset Zigbee2MQTT didn't hear of)
gets the same list on request ("again"), made from what Zigbee2MQTT still believes.

Nothing is sent by itself: a device may be coming back for another room.

Part of Tracker (tracker.py): these methods use its lock and data.
"""

from __future__ import annotations

import time
from typing import Any

import device_settings
from tracker_base import MAX_SETUP, STATUS_ACTIVE, _iso_ts, _now

# How long after it came back a device is offered its old setup.
OFFER_DAYS = 30
# After this many failures in a row the device is asleep or out of reach, and the rest isn't tried.
GIVE_UP = 2
NOT_TRIED = "Not tried: the device doesn't answer"
NOT_IN_SNAPSHOT = "That device isn't in this snapshot"


class PutBackMixin:
    """What a device had, and giving it back."""

    # ------------------------------------------------------------ keeping it

    def _keep_setup(self, record: dict) -> None:
        """The device just left Zigbee2MQTT. Caller holds the lock and has set its status and removed_at."""
        if record.get("instance") not in self.mqtt_topics or record.get("type") == "Coordinator":
            return
        before = record.get("setup") or {}
        setup = self._setup_of(record)
        if before.get("back") and time.time() - _iso_ts(before["back"]) < OFFER_DAYS * 86400:
            # It was paired again and left before everything was put back: what it still missed is kept too.
            if (setup["name"] or "").lower() in ("", record["ieee"]):
                setup["name"] = before["name"]
            setup["options"] = {**before["options"], **setup["options"]}
            for kind, field in (("groups", "id"), ("bindings", "key")):
                known = {i[field] for i in setup[kind]}
                setup[kind] += [i for i in before[kind] if i[field] not in known]
        record["setup"] = setup

    def _setup_of(self, record: dict) -> dict:
        ieee, groups = record["ieee"], self.replacement_groups(record["ieee"])
        return {
            "at": _now(),
            "back": None,
            "name": record.get("friendly_name"),
            "options": dict(record.get("z2m_options") or {}),
            "groups": [{"id": g["id"], "eps": g["eps"]} for g in groups],
            "bindings": [
                {k: b[k] for k in ("key", "ep", "cluster", "target")}
                for b in self.replacement_bindings(ieee)
                if not self._is_coordinator_target(b)
            ][:MAX_SETUP],
        }

    def _setup_back(self, record: dict) -> None:
        """The device is in Zigbee2MQTT's list again. Caller holds the lock."""
        setup = record.get("setup")
        if setup and not setup.get("back"):
            if record.get("successor"):
                # Its place was taken by a replacement.
                record.pop("setup")
            else:
                setup["back"] = _now()

    # ------------------------------------------------------------ what is missing

    def _put_back_target(self, ieee: str) -> tuple[dict | None, str | None]:
        """Caller holds the lock."""
        record, error = self._admin_target(ieee)
        if record is None:
            return None, error
        if (record.get("interview_state") or "SUCCESSFUL") != "SUCCESSFUL":
            return None, "Zigbee2MQTT is still finding out what this device is"
        return record, None

    def _put_back_items(self, record: dict, again: bool = False, snap: dict | None = None) -> list[dict]:
        """What the device had and lacks now: {"id", "kind", ...what the page shows, "blocked"}. With `again`
        everything it has according to Zigbee2MQTT, to send once more. With `snap` (the device in a snapshot,
        tracker_setups.py) everything that differs from it. Caller holds the lock."""
        ieee, bt = record["ieee"], record["instance"]
        setup = snap or (self._setup_of(record) if again else record.get("setup") or {})
        names = self.groups.get(bt) or {}
        out: list[dict] = []
        name = setup.get("name")
        if not again and name and name != record.get("friendly_name") and name.lower() != ieee:
            taken = (self.names.get(bt) or {}).get(name) or name in names.values()
            out.append({"id": "name", "kind": "name", "name": name, "blocked": "taken" if taken else None})
        if not again:
            rows = {r["key"]: r for r in self._option_rows(ieee)}
            had = setup.get("options") or {}
            if snap:
                had = {**{key: None for key, row in rows.items() if row["value"] is not None}, **had}
            for key, value in had.items():
                # After pairing only one Zigbee2MQTT has no value for: another value was chosen since.
                if key in rows and (rows[key]["value"] != value if snap else rows[key]["value"] is None):
                    out.append({"id": f"option:{key}", "kind": "option", "key": key, "value": value, "blocked": None})
        pairs = self.group_endpoints.get(bt) or {}
        for group in setup.get("groups") or []:
            gid, eps = group["id"], group["eps"]
            has = [ep for i, ep in pairs.get(gid) or [] if i == ieee]
            if gid not in names or (not again and has and not set(eps) - set(has)):
                continue
            out.append(
                {"id": f"group:{gid}", "kind": "group", "group": gid, "name": names[gid], "eps": eps, "blocked": None}
            )
        present = {b["key"] for b in record.get("bindings") or []}
        for binding in setup.get("bindings") or []:
            if not again and binding["key"] in present:
                continue
            target = binding["target"]
            if target.startswith("group:"):
                blocked = None if target[6:] in names else "gone"
            else:
                other = self.data["devices"].get(target.partition("/")[0]) or {}
                blocked = None if other.get("status") == STATUS_ACTIVE and other.get("instance") == bt else "gone"
            label = self.binding_label(bt, binding)
            out.append({"id": f"bind:{binding['key']}", "kind": "binding", "label": label, "blocked": blocked})
        if again or snap:
            values = snap["settings"] if snap else record.get("device_settings") or {}
            now = record.get("device_settings") or {}
            specs, kind = self.setting_specs.get(ieee) or {}, self.setting_kinds.get(ieee)
            fits, _ = device_settings.fitting(values, specs)
            rows = [
                {"key": k, "was": v}
                for k, v in fits.items()
                if device_settings.blocked(k, kind) is None and not (snap and now.get(k) == v)
            ]
        else:
            rows = [r for r in self.settings_drift(record) if r["blocked"] is None]
        out += [
            {"id": f"set:{r['key']}", "kind": "setting", "key": r["key"], "value": r["was"], "blocked": None}
            for r in rows
        ]
        return out[:MAX_SETUP]

    def put_back_offer(self, record: dict) -> dict | None:
        """{"at", "n"} for a device that came back without everything it had, for its page. Caller holds the lock."""
        setup = record.get("setup") or {}
        back = _iso_ts(setup.get("back"))
        if not back or record.get("status") != STATUS_ACTIVE or time.time() - back > OFFER_DAYS * 86400:
            return None
        if self._put_back_target(record["ieee"])[0] is None:
            return None
        n = sum(1 for i in self._put_back_items(record) if not i["blocked"] and i["kind"] != "setting")
        return {"at": setup["back"], "n": n} if n else None

    def put_back_plan(self, ieee: str, again: bool = False, snap_id: str = "") -> dict:
        snap = self.setup_device(snap_id, ieee) if snap_id else None
        if snap_id and snap is None:
            return {"ok": False, "refused": True, "error": NOT_IN_SNAPSHOT}
        with self.lock:
            record, error = self._put_back_target(ieee)
            if record is None:
                return {"ok": False, "refused": True, "error": error}
            items = self._put_back_items(record, again, snap)
            return {"ok": True, "items": items, "battery": self.is_battery_device(record)}

    def put_back_dismiss(self, ieee: str) -> dict:
        with self.lock:
            record = self.data["devices"].get(ieee) or {}
            if record.pop("setup", None):
                self._changed(structural=True)
        return {"ok": True}

    # ------------------------------------------------------------ giving it back

    def put_back(self, ieee: str, ids: Any, again: bool = False, snap_id: str = "") -> dict:
        """Send the chosen items, one after the other. {"ok", "results": [{"id", "ok", "error"}]}."""
        snap = self.setup_device(snap_id, ieee) if snap_id else None
        if snap_id and snap is None:
            return {"ok": False, "refused": True, "error": NOT_IN_SNAPSHOT}
        with self.lock:
            record, error = self._put_back_target(ieee)
            if record is None:
                return {"ok": False, "refused": True, "error": error}
            wanted = set(ids) if isinstance(ids, list) and all(isinstance(i, str) for i in ids) else set()
            items = [i for i in self._put_back_items(record, again, snap) if i["id"] in wanted and not i["blocked"]]
            if not items:
                return {"ok": False, "refused": True, "error": "Nothing to put back"}
            base_topic = record["instance"]
        results: list[dict] = []
        silent = 0
        settings = [i for i in items if i["kind"] == "setting"]
        for item in [i for i in items if i["kind"] != "setting"]:
            asks_device = item["kind"] in ("group", "binding")
            if asks_device and silent >= GIVE_UP:
                results.append({"id": item["id"], "ok": False, "error": NOT_TRIED})
                continue
            error = self._put_back_one(base_topic, ieee, item)
            if asks_device:
                silent = silent + 1 if error else 0
            results.append({"id": item["id"], "ok": error is None, "error": error})
        if settings:
            results += self._put_back_settings(ieee, settings, silent >= GIVE_UP)
        bad = [r for r in results if not r["ok"]]
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is not None:
                done = len(results) - len(bad)
                detail = f"{done} of {len(results)}"
                self._add_event(_now(), base_topic, ieee, record.get("friendly_name"), "set up again", detail)
                self._changed(structural=True)
        return {"ok": True, "results": results}

    def _put_back_one(self, base_topic: str, ieee: str, item: dict) -> str | None:
        """Why this one failed, or None."""
        if item["kind"] == "name":
            result = self.rename(ieee, item["name"])
        elif item["kind"] == "option":
            result = self.set_device_options(ieee, {item["key"]: item["value"]})
        elif item["kind"] == "group":
            result = self._put_in_group(base_topic, ieee, item)
        else:
            result = self._bind_again(base_topic, ieee, item["id"].removeprefix("bind:"))
        return None if result["ok"] else result.get("error") or "No response from Zigbee2MQTT"

    def _put_in_group(self, base_topic: str, ieee: str, item: dict) -> dict:
        with self.lock:
            known = self.endpoint_io.get(ieee) or {}
            first = next((int(ep) for ep, io in known.items() if "genGroups" in io["in"] and ep.isdigit()), 1)
        members = [(ieee, ep) for ep in item["eps"] or [first]]
        return self._one_change(
            base_topic,
            lambda: (
                {"ok": False, "error": "The device didn't answer"}
                if self._ask_members(base_topic, item["group"], "add", members)
                else {"ok": True}
            ),
        )

    def _bind_again(self, base_topic: str, ieee: str, key: str) -> dict:
        ep, _, rest = key.partition(":")
        cluster, _, target = rest.partition(">")
        payload: dict[str, Any] = {"from": ieee, "clusters": [cluster]}
        if ep.isdigit():
            payload["from_endpoint"] = int(ep)
        if target.startswith("group:"):
            # Zigbee2MQTT only accepts a group's name as a bind target.
            payload["to"] = (self.groups.get(base_topic) or {}).get(target[6:])
        else:
            payload["to"], _, to_ep = target.partition("/")
            if to_ep.isdigit():
                payload["to_endpoint"] = int(to_ep)
        answer = self._ask(base_topic, "device/bind", payload, 30)
        return {"ok": False, "error": "The device didn't accept it"} if answer["data"].get("failed") else answer

    def _put_back_settings(self, ieee: str, items: list[dict], silent: bool) -> list[dict]:
        if silent:
            return [{"id": i["id"], "ok": False, "error": NOT_TRIED} for i in items]
        answer = self._send_settings([(ieee, {i["key"]: i["value"] for i in items})])
        row = (answer.get("results") or [{}])[0]
        error = answer.get("error") or row.get("error")
        failed = row.get("failed") or {}
        return [
            {"id": i["id"], "ok": not error and i["key"] not in failed, "error": error or failed.get(i["key"])}
            for i in items
        ]
