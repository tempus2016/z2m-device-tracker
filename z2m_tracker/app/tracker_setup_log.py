"""The changes made from this app on a Zigbee2MQTT network, each with a way back.

Every change goes out as a request to Zigbee2MQTT (Tracker.request) or as a set command for a setting, so it is
noted there: what it was before, and what was asked for. Only changes Zigbee2MQTT accepted are kept, the newest
MAX_LOG. What is changed on Zigbee2MQTT's own page is not in this list (the snapshots in tracker_setups.py find it).

An entry: {"id", "at", "net", "kind", "ieee", "gid", "name", "old", "new", "undone"}. Kinds, and their old and new:

- name: a device's name. options, settings: {key: value} of a device; None is the default, or not known.
- bound, unbound: new or old is a list of binding keys ("1:genOnOff>0x.../1").
- removed: a device taken off the network. There is no way back but pairing it again.
- group_made, group_deleted: old of a deleted one is {"name", "members", "options"}. Scenes live in the devices.
- group_name, group_options: as for a device. joined, left: new or old is a list of [ieee, endpoint].

Undoing only touches what is still as the change left it: anything changed again since is left alone. It is sent
like any other change, so it is an entry of its own and can be undone too.

Part of Tracker (tracker.py): these methods use its lock and data.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

import device_settings
from tracker_base import STATUS_ACTIVE, _display_name, _iso_ts, _now
from tracker_device_options import shown_option
from tracker_group_edit import group_options

MAX_LOG = 200
SHOWN = 100
# Members that join or leave one after the other are one change.
ONE_CHANGE = 120
# Zigbee2MQTT's lists follow a change a little later: until then nothing is said about it.
SETTLE = 15
KINDS = frozenset(
    {
        "name",
        "options",
        "settings",
        "bound",
        "unbound",
        "removed",
        "group_made",
        "group_deleted",
        "group_name",
        "group_options",
        "joined",
        "left",
    }
)
MOVED = "It was changed again since"
GONE = "That change is no longer in the list"


def clean_log(raw: Any) -> list[dict]:
    """The list from history.json or a backup."""
    out = []
    for e in raw if isinstance(raw, list) else []:
        if not isinstance(e, dict) or e.get("kind") not in KINDS:
            continue
        if not all(isinstance(e.get(k), str) for k in ("id", "at", "net")) or not _iso_ts(e["at"]):
            continue
        if e["kind"] in ("options", "settings", "group_options"):
            fits = isinstance(e.get("old"), dict) and isinstance(e.get("new"), dict)
        elif e["kind"] == "group_deleted":
            old = e.get("old")
            fits = isinstance(old, dict) and isinstance(old.get("name"), str) and _pairs(old.get("members")) is not None
        elif e["kind"] in ("joined", "left"):
            fits = bool(_pairs(e.get("new" if e["kind"] == "joined" else "old")))
        elif e["kind"] in ("bound", "unbound"):
            keys = e.get("new" if e["kind"] == "bound" else "old")
            fits = isinstance(keys, list) and bool(keys) and all(isinstance(k, str) and ">" in k for k in keys)
        else:
            fits = True
        target = e.get("gid") if e["kind"].startswith("group") or e["kind"] in ("joined", "left") else e.get("ieee")
        if fits and isinstance(target, str):
            out.append(
                {k: e.get(k) for k in ("id", "at", "net", "kind", "ieee", "gid", "name", "old", "new", "undone")}
            )
    return out[-MAX_LOG:]


def _pairs(raw: Any) -> list[list] | None:
    """[[ieee, endpoint]], or None when it is something else."""
    if not isinstance(raw, list):
        return None
    good = all(isinstance(p, list) and len(p) == 2 and isinstance(p[0], str) and isinstance(p[1], int) for p in raw)
    return raw if good else None


def split_key(key: str) -> dict:
    """A binding's key as the parts it is made of."""
    ep, _, rest = key.partition(":")
    cluster, _, target = rest.partition(">")
    return {"key": key, "ep": ep, "cluster": cluster, "target": target}


class SetupLogMixin:
    """Noting changes, and undoing one."""

    # ------------------------------------------------------------ noting

    def _before_change(self, bt: str, path: str, p: dict) -> list[dict]:
        """What a request is about to change, as entries without a time."""
        with self.lock:
            if bt not in self.mqtt_topics:
                return []
            if path.startswith("group/"):
                return self._before_group_change(bt, path, p)
            ieee = str(p.get("from") or p.get("target") or p.get("id") or "")
            record = self.data["devices"].get(ieee)
            if record is None:
                return []
            base = {"kind": "", "ieee": ieee, "name": _display_name(record) or ieee, "old": None, "new": None}
            if path == "device/rename":
                old = record.get("friendly_name")
                return [{**base, "kind": "name", "old": old, "new": p.get("to")}] if old != p.get("to") else []
            if path == "device/remove":
                return [{**base, "kind": "removed"}]
            if path == "device/options":
                rows, sent = {r["key"]: r for r in self._option_rows(ieee)}, p.get("options") or {}
                new = {k: shown_option(rows[k], v) for k, v in sent.items() if k in rows}
                new = {k: v for k, v in new.items() if v != rows[k]["value"]}
                return (
                    [{**base, "kind": "options", "old": {k: rows[k]["value"] for k in new}, "new": new}] if new else []
                )
            present = {b["key"] for b in record.get("bindings") or [] if not self._is_coordinator_target(b)}
            if path == "device/binds/clear":
                return [{**base, "kind": "unbound", "old": sorted(present)}] if present else []
            if path in ("device/bind", "device/unbind"):
                keys = self._binding_keys(bt, record, p)
                if path == "device/bind":
                    keys = [k for k in keys if k not in present]
                    return [{**base, "kind": "bound", "new": keys}] if keys else []
                keys = [k for k in keys if k in present]
                return [{**base, "kind": "unbound", "old": keys}] if keys else []
        return []

    def _binding_keys(self, bt: str, record: dict, p: dict) -> list[str]:
        """The keys of the bindings a bind or unbind request is about. Caller holds the lock."""
        to, groups = str(p.get("to") or ""), self.groups.get(bt) or {}
        gid = next((g for g, name in groups.items() if name == to), to if to in groups else None)
        ieee = to if to in self.data["devices"] else (self.names.get(bt) or {}).get(to)
        target = f"group:{gid}" if gid and ieee is None else f"{ieee}/{p.get('to_endpoint') or 1}"
        if gid is None and (ieee is None or self._is_coordinator_target({"target": target})):
            return []
        return [f"{p.get('from_endpoint') or 1}:{c}>{target}" for c in p.get("clusters") or []]

    def _before_group_change(self, bt: str, path: str, p: dict) -> list[dict]:
        """Caller holds the lock."""
        names, members = self.groups.get(bt) or {}, self.group_endpoints.get(bt) or {}
        if path == "group/add":
            return [{"kind": "group_made", "gid": None, "name": p.get("friendly_name"), "old": None, "new": None}]
        if path == "group/members/remove_all":
            ieee, ep = self._member_of(bt, p)
            found = {g: [[i, e] for i, e in pairs if i == ieee and ep in (None, e)] for g, pairs in members.items()}
            return [
                {"kind": "left", "gid": g, "name": names.get(g), "old": pairs, "new": None}
                for g, pairs in found.items()
                if pairs and g in names and all(e is not None for _, e in pairs)
            ]
        wanted = str(p.get("group") or p.get("from") or p.get("id") or "")
        gid = wanted if wanted in names else next((g for g, name in names.items() if name == wanted), None)
        if gid is None:
            return []
        base = {"kind": "", "gid": gid, "name": names[gid], "old": None, "new": None}
        pairs = [[i, e] for i, e in members.get(gid) or [] if e is not None]
        options = self._group_settings(bt, gid)
        if path == "group/rename":
            return [{**base, "kind": "group_name", "old": names[gid], "new": p.get("to")}]
        if path == "group/remove":
            return [
                {**base, "kind": "group_deleted", "old": {"name": names[gid], "members": pairs, "options": options}}
            ]
        if path == "group/options":
            new = group_options({gid: {**_as_config(options), **(p.get("options") or {})}})[gid]
            new = {k: v for k, v in new.items() if options.get(k) != v}
            old = {k: options.get(k) for k in new}
            return [{**base, "kind": "group_options", "old": old, "new": new}] if new else []
        if path in ("group/members/add", "group/members/remove"):
            ieee, ep = self._member_of(bt, p)
            mine = [x for x in pairs if x[0] == ieee and ep in (None, x[1])]
            if path.endswith("remove"):
                return [{**base, "kind": "left", "old": mine}] if mine else []
            return [] if mine else [{**base, "kind": "joined", "new": [[ieee, ep or 1]]}]
        return []

    def _group_settings(self, bt: str, gid: str) -> dict:
        """A group's settings in the page's words; the defaults when Zigbee2MQTT lists none for it."""
        return (self.group_options.get(bt) or {}).get(gid) or group_options({gid: {}})[gid]

    def _member_of(self, bt: str, p: dict) -> tuple[str, int | None]:
        """Who a request about a group's member means: older versions take "device/endpoint" in one text."""
        who = str(p.get("device") or "")
        ieee, _, ep = who.partition("/")
        if ieee not in self.data["devices"]:
            ieee, ep = (self.names.get(bt) or {}).get(who) or who, ""
        return ieee, p.get("endpoint") or (int(ep) if ep.isdigit() else None)

    def _note_changes(self, bt: str, entries: list[dict], answer: dict) -> None:
        """Zigbee2MQTT accepted the request these entries are about."""
        data = answer.get("data") if isinstance(answer.get("data"), dict) else {}
        failed = [str(c) for c in data.get("failed") or []] if isinstance(data.get("failed"), list) else []
        for entry in entries:
            if entry["kind"] == "group_made":
                entry["gid"] = str(data.get("id") or "") or None
                if entry["gid"] is None:
                    continue
            if entry["kind"] in ("bound", "unbound") and failed:
                side = "new" if entry["kind"] == "bound" else "old"
                entry[side] = [k for k in entry[side] if split_key(k)["cluster"] not in failed]
                if not entry[side]:
                    continue
            self._note_change(bt, entry)

    def _note_change(self, bt: str, entry: dict) -> None:
        with self.lock:
            log = self.data.setdefault("setup_log", [])
            last = log[-1] if log else None
            side = {"joined": "new", "left": "old"}.get(entry["kind"])
            if (
                side
                and last
                and not last["undone"]
                and all(last[k] == entry.get(k, bt) for k in ("kind", "gid", "net"))
                and time.time() - _iso_ts(last["at"]) < ONE_CHANGE
            ):
                last[side] += [pair for pair in entry[side] if pair not in last[side]]
                last["at"] = _now()
            else:
                row = {"id": uuid.uuid4().hex[:12], "at": _now(), "net": bt, "ieee": None, "gid": None, "undone": None}
                log.append({**row, **entry})
                del log[:-MAX_LOG]
            self._changed(structural=False)

    def _note_settings_sent(self, ieee: str, old: dict, new: dict) -> None:
        """Settings were sent to a device: {key: value} before and after."""
        with self.lock:
            record = self.data["devices"].get(ieee)
            if record is None or not new:
                return
            entry = {"kind": "settings", "ieee": ieee, "name": _display_name(record) or ieee}
            self._note_change(record["instance"], {**entry, "old": {k: old.get(k) for k in new}, "new": new})

    # ------------------------------------------------------------ what can be undone

    def _still_there(self, e: dict) -> Any:
        """What of a change is still as it left it, and can be undone; empty when nothing is. Caller holds the lock."""
        bt, kind, gid = e["net"], e["kind"], e.get("gid")
        names = self.groups.get(bt) or {}
        if kind == "group_deleted":
            taken = {*names.values(), *(self.names.get(bt) or {})}
            return gid not in names and e["old"]["name"] not in taken
        if kind in ("group_made", "group_name", "group_options", "joined", "left"):
            if gid not in names:
                return None
            if kind == "group_made":
                return True
            if kind == "group_name":
                return names[gid] == e["new"] and bool(e["old"])
            if kind == "group_options":
                options = self._group_settings(bt, gid)
                return {k: v for k, v in e["old"].items() if options.get(k) == e["new"].get(k)}
            now_in = [[i, x] for i, x in (self.group_endpoints.get(bt) or {}).get(gid) or []]
            if kind == "joined":
                return [p for p in e["new"] if p in now_in]
            active = {i for i, r in self.data["devices"].items() if r.get("status") == STATUS_ACTIVE}
            return [p for p in e["old"] if p not in now_in and p[0] in active]
        record, _ = self._admin_target(e["ieee"])
        if record is None or record["instance"] != bt or kind == "removed":
            return None
        if kind == "name":
            return record.get("friendly_name") == e["new"] and bool(e["old"])
        if kind == "options":
            rows = {r["key"]: r["value"] for r in self._option_rows(e["ieee"])}
            return {k: v for k, v in e["old"].items() if k in rows and rows[k] == e["new"].get(k)}
        if kind == "settings":
            now, lock = self._power_on_values(record), self.setting_kinds.get(e["ieee"])
            same = {k: v for k, v in e["old"].items() if v is not None and now.get(k) == e["new"].get(k)}
            return {k: v for k, v in same.items() if device_settings.blocked(k, lock) is None}
        present = {b["key"] for b in record.get("bindings") or []}
        if kind == "bound":
            return [k for k in e["new"] if k in present]
        return [k for k in e["old"] if k not in present and self._bind_target_there(bt, split_key(k)["target"])]

    def _bind_target_there(self, bt: str, target: str) -> bool:
        if target.startswith("group:"):
            return target[6:] in (self.groups.get(bt) or {})
        other = self.data["devices"].get(target.partition("/")[0]) or {}
        return other.get("status") == STATUS_ACTIVE and other.get("instance") == bt

    def setup_log(self, bt: str) -> list[dict]:
        """The network's changes for the page, newest first. "undo": "yes", "wait" (just made), "moved", "no"."""
        with self.lock:
            out = []
            for e in reversed([e for e in self.data.get("setup_log") or [] if e["net"] == bt][-SHOWN:]):
                row = {**e, "labels": self._change_labels(e)}
                if e["kind"] == "removed":
                    row["undo"] = "no"
                elif e["undone"]:
                    row["undo"] = "no"
                elif self._still_there(e):
                    row["undo"] = "yes"
                else:
                    row["undo"] = "wait" if time.time() - _iso_ts(e["at"]) < SETTLE else "moved"
                out.append(row)
            return out

    def _change_labels(self, e: dict) -> list[str]:
        """The names of the members or bindings a change is about."""
        side = e["old"] if e["kind"] in ("left", "unbound") else e["new"]
        if e["kind"] in ("joined", "left"):
            return list(dict.fromkeys(self.zha_name(i) for i, _ in side))
        if e["kind"] in ("bound", "unbound"):
            return [self.binding_label(e["net"], split_key(k)) for k in side]
        return []

    # ------------------------------------------------------------ undoing

    def undo_change(self, change_id: str, confirm: bool = False) -> dict:
        """Put back what one change changed. {"ok", "failed": [what didn't], "waiting": sent, no answer yet}."""
        with self.lock:
            entry = next((e for e in self.data.get("setup_log") or [] if e["id"] == change_id), None)
            if entry is None:
                return {"ok": False, "refused": True, "error": GONE}
            todo = None if entry["undone"] else self._still_there(entry)
            if not todo:
                return {"ok": False, "refused": True, "error": MOVED}
        result = self._send_undo(entry, todo, confirm)
        if result["ok"] and not result.get("failed"):
            with self.lock:
                entry["undone"] = _now()
                self._changed(structural=False)
        return result

    def _send_undo(self, e: dict, todo: Any, confirm: bool) -> dict:
        bt, kind, gid, ieee = e["net"], e["kind"], e["gid"], e["ieee"]
        if kind == "name":
            return self.rename(ieee, e["old"])
        if kind == "options":
            return self.set_device_options(ieee, todo)
        if kind == "settings":
            return self._undo_settings(ieee, todo)
        if kind in ("bound", "unbound"):
            send = self._unbind_key if kind == "bound" else self._bind_again
            answers = {key: send(bt, ieee, key) for key in todo}
            with self.lock:
                failed = [self.binding_label(bt, split_key(k)) for k, a in answers.items() if not a["ok"]]
            if len(failed) == len(answers):
                return {"ok": False, "error": next(iter(answers.values()))["error"]}
            return {"ok": True, "failed": failed}
        if kind == "group_made":
            return self.delete_group(bt, gid, confirm=confirm)
        if kind == "group_name":
            return self.change_group(bt, gid, raw_name=e["old"])
        if kind == "group_options":
            return self.change_group(bt, gid, raw_options=todo)
        if kind == "group_deleted":
            return self._make_group_again(bt, gid, e["old"], confirm)
        members = [{"ieee": i, "endpoint": ep} for i, ep in todo]
        add, remove = ([], members) if kind == "joined" else (members, [])
        return self.change_group_members(bt, gid, add, remove, confirm)

    def _undo_settings(self, ieee: str, values: dict) -> dict:
        answer = self._send_settings([(ieee, values)])
        row = (answer.get("results") or [{}])[0]
        error = answer.get("error") or row.get("error")
        if error:
            return {"ok": False, "error": error}
        failed = row.get("failed") or {}
        if failed and len(failed) == len(values):
            return {"ok": False, "error": next(iter(failed.values()))}
        return {"ok": True, "failed": list(failed), "waiting": bool(row.get("waiting"))}

    def _make_group_again(self, bt: str, gid: str, old: dict, confirm: bool) -> dict:
        with self.lock:
            able = {(i["ieee"], i["endpoint"]) for i in self.groupable(bt).get("items") or []}
        members = [{"ieee": i, "endpoint": ep} for i, ep in old["members"] if (i, ep) in able]
        lost = [self.zha_name(i) for i, ep in old["members"] if (i, ep) not in able]
        made = self.create_group(bt, old["name"], gid, members, confirm)
        if not made["ok"]:
            return made
        plain = group_options({gid: {}})[gid]
        options = {k: v for k, v in (old.get("options") or {}).items() if k in plain and v != plain[k]}
        if options:
            # The group list with the new group may still be on its way: the group is asked for by number.
            answer = self._ask(bt, "group/options", {"id": gid, "options": _as_config(options)})
            if not answer["ok"]:
                return {"ok": False, "error": answer["error"]}
        return {"ok": True, "failed": list(dict.fromkeys((made.get("failed") or []) + lost))}

    def _unbind_key(self, bt: str, ieee: str, key: str) -> dict:
        b = split_key(key)
        payload: dict[str, Any] = {"from": ieee, "clusters": [b["cluster"]]}
        if b["ep"].isdigit():
            payload["from_endpoint"] = int(b["ep"])
        if b["target"].startswith("group:"):
            payload["to"] = (self.groups.get(bt) or {}).get(b["target"][6:])
        else:
            payload["to"], _, to_ep = b["target"].partition("/")
            if to_ep.isdigit():
                payload["to_endpoint"] = int(to_ep)
        with self.lock:
            # So that it isn't reported as a binding the device lost.
            self._unbinds[ieee] = time.time()
        answer = self._ask(bt, "device/unbind", payload, 30)
        ok = answer["ok"] and not answer["data"].get("failed")
        if not ok:
            with self.lock:
                self._unbinds.pop(ieee, None)
            return {"ok": False, "error": answer["error"] or "The device didn't accept it"}
        return {"ok": True, "error": None}


def _as_config(options: dict) -> dict:
    """A group's settings in the page's words, as Zigbee2MQTT keeps them (tracker_group_edit.group_options)."""
    out = {k: v for k, v in options.items() if k not in ("ha_shown", "ha_name") and v not in (None, "", [])}
    if options.get("ha_shown") is False:
        out["homeassistant"] = None
    elif options.get("ha_name"):
        out["homeassistant"] = {"name": options["ha_name"]}
    return out
