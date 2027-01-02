"""MQTT intake: device lists, events, availability, commands and state messages from Zigbee2MQTT.

Part of Tracker (tracker.py): these methods use its lock, data and metrics.
"""

from __future__ import annotations

import logging
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

import device_settings
import motion_blind
import power_on
import report_pattern
import safety_tests
import sources
import stand_in
import walk_test
from health import (
    MISMATCH_MESSAGES,
    offline_timing,
)
from history_import import IEEE_RE, _features
from odd_readings import CHECKED as ODD_KEYS
from odd_readings import believable
from odd_readings import note as note_odd_reading
from payload_keys import MERGE_SECONDS as PAYLOAD_MERGE_SECONDS
from payload_keys import SHOW_DAYS as PAYLOAD_SHOW_DAYS
from payload_keys import describe as describe_payload_change
from payload_keys import merge as merge_payload_change
from payload_keys import observe as observe_payload_keys
from reporting import note_sent as note_reporting_sent
from storage import is_resting
from stuck import observe as observe_stuck
from stuck import seed as seed_stuck
from stuck import unseeded as stuck_unseeded
from tracker_base import (
    _REPORTED_TOLERANCE,
    COMMAND_BURST,
    COMMAND_TIMEOUT,
    EVENT_TYPES,
    MAX_DETAIL,
    MAX_DEVICES,
    MAX_EVENT_DEVICES,
    MAX_OUTAGES,
    MAX_PAYLOAD,
    MAX_RETAINED_COMMANDS,
    MAX_UNLISTED_AVAILABILITY,
    MEASURE_KEYS,
    RETAINED_COMMAND_PREVIEW,
    SHRINK_HOLD_SECONDS,
    SHRINK_MIN_DEVICES,
    STATUS_ACTIVE,
    STATUS_REMOVED,
    USAGE_LIMIT,
    USAGE_MAX_AGE,
    Z2M_ONLY_FIELDS,
    _endpoint_clusters,
    _endpoint_io,
    _expected_reply,
    _expose_spec,
    _exposed_properties,
    _finite,
    _ieee,
    _list_label,
    _loads,
    _max_time,
    _model_key,
    _new_record,
    _now,
    _only_reported_values,
    _option_names,
    _pairing_step,
    _permit_opening,
    _ping_address,
    _reply_matches,
    _set_current_name,
    _setting_specs,
    _stack_of,
    _stamp_offline_since,
    _text,
    _version,
    trim_events,
)
from tracker_device_options import option_specs

_LOGGER = logging.getLogger("z2m_tracker")

# How old a repeated last_seen must be before the message counts as a replay. Stored times are cut to whole
# seconds, so real messages in quick succession can carry the same one.
REPLAY_AGE_SECONDS = 60


class IntakeMixin:
    """MQTT intake: device lists, events, availability, commands and state messages from Zigbee2MQTT."""

    # ------------------------------------------------------------------- MQTT

    def handle_message(self, base_topic: str, topic: str, payload: bytes, retained: bool = False) -> None:
        """Handle one MQTT message. Never raises: a bad message must not stop the MQTT thread."""
        if len(payload) > MAX_PAYLOAD:
            self._log_bad_message(topic, f"payload of {len(payload)} bytes is too large")
            return
        try:
            self._handle_message(base_topic, topic, payload, retained)
        except ValueError:
            return
        except Exception as err:  # noqa: BLE001 - malformed input from the broker
            self._log_bad_message(topic, f"{type(err).__name__}: {err}")

    def _log_bad_message(self, topic: str, reason: str) -> None:
        # At most once a minute, so a flood of bad messages can't flood the log.
        if time.time() - self._bad_message_logged >= 60:
            self._bad_message_logged = time.time()
            _LOGGER.warning("Ignored a malformed MQTT message on %s (%s)", _text(topic), _text(reason))

    def _handle_message(self, base_topic: str, topic: str, payload: bytes, retained: bool = False) -> None:
        rest = topic[len(base_topic) + 1 :]
        text = payload.decode("utf-8", errors="ignore")
        try:
            with self.lock:
                if rest.startswith("bridge/"):
                    if rest == "bridge/devices":
                        parsed = _loads(text)
                        if isinstance(parsed, list):
                            self._handle_devices(base_topic, parsed)
                            self._note_external(base_topic, parsed)
                            self.refresh_stand_ins()
                    elif rest == "bridge/event":
                        parsed = _loads(text)
                        if isinstance(parsed, dict):
                            self._handle_event(base_topic, parsed)
                    elif rest.startswith("bridge/response/"):
                        parsed = _loads(text)
                        if isinstance(parsed, dict):
                            self._handle_response(base_topic, rest[len("bridge/response/") :], parsed)
                    elif rest == "bridge/info":
                        parsed = _loads(text)
                        if isinstance(parsed, dict):
                            self._handle_info(base_topic, parsed)
                    elif rest == "bridge/state":
                        self._handle_bridge_state(base_topic, text)
                        self.refresh_stand_ins()
                    elif rest == "bridge/request/permit_join":
                        self._handle_permit_request(base_topic, text)
                    elif rest == "bridge/groups":
                        parsed = _loads(text)
                        if isinstance(parsed, list):
                            self._handle_groups(base_topic, parsed)
                    elif rest == "bridge/health":
                        parsed = _loads(text)
                        if isinstance(parsed, dict):
                            self._handle_bridge_health(base_topic, parsed)
                    elif rest == "bridge/logging":
                        parsed = _loads(text)
                        if isinstance(parsed, dict):
                            self._handle_log(base_topic, parsed)
                    elif rest in ("bridge/converters", "bridge/extensions"):
                        parsed = _loads(text)
                        if isinstance(parsed, list):
                            self._handle_extras(base_topic, rest[len("bridge/") :], parsed)
                    return
                if rest.endswith("/availability"):
                    self._handle_availability(base_topic, rest[: -len("/availability")], text)
                    self.refresh_stand_ins()
                    return
                if rest.endswith(("/response/set", "/response/get")):
                    # Zigbee2MQTT 2.15 and later answer a command sent to <name>/request/set.
                    self._answer_waiting(text)
                    return
                if rest.endswith("/set") or "/set/" in rest:
                    self._handle_command(base_topic, rest, retained, text)
                    return
                if rest.endswith("/get") or "/get/" in rest:
                    return
                self._handle_state(base_topic, rest, text, retained)
        except ValueError:
            return

    def _record_for(self, base_topic: str, name: str) -> dict | None:
        ieee = self.names.get(base_topic, {}).get(name)
        return self.data["devices"].get(ieee) if ieee else None

    def _handle_devices(self, base_topic: str, devices: list[dict]) -> None:
        now = _now()
        records = self.data["devices"]
        # ZHA sends no join and leave events: its device list changing is the only sign, so a device
        # appearing in it or going from it also counts (and alerts) as joined or left.
        zha = _stack_of(base_topic) != "z2m"
        # Wi-Fi, Bluetooth and a hub's devices have no joining or leaving a network: a device coming or going is only added or removed.
        joins = zha and sources.can_fire("joined", base_topic)
        tracking_already = any(record["instance"] == base_topic for record in records.values())
        listed: set[str] = set()
        names: dict[str, str] = {}
        changed = False

        entries = [(d, _ieee(d.get("ieee_address"))) for d in devices if isinstance(d, dict)]
        entries = [(d, ieee) for d, ieee in entries if ieee]
        present = {ieee for _, ieee in entries}
        if self._hold_shrinking_list(base_topic, present, now):
            return
        # Devices both ZHA and Zigbee2MQTT list, whose record is on the other one (migration.py).
        elsewhere = self._note_both_sides(base_topic, devices, present)
        waiting: set[str] = set()

        for device, ieee in entries:
            listed.add(ieee)
            raw_name = device.get("friendly_name")
            if ieee in elsewhere:
                if isinstance(raw_name, str):
                    waiting.add(raw_name)
                continue
            name = _text(raw_name)
            if name:
                # Topics carry the name exactly as Zigbee2MQTT has it, spaces and all, so match on that.
                names[raw_name] = ieee

            record = records.get(ieee)
            if record is None:
                if not self._room_for_device(base_topic):
                    listed.discard(ieee)
                    continue
                record = _new_record(ieee, base_topic)
                record["first_seen"] = now
                records[ieee] = record
                self._unforget(ieee)
                changed = True
                if tracking_already:
                    self._add_event(
                        now, base_topic, ieee, name, "added", f"Appeared in the {_list_label(base_topic)} device list"
                    )
                    if joins:
                        self._add_event(now, base_topic, ieee, name, "joined", "", notify=True)
                        self._mesh_changed(base_topic, "joined", {**record, "friendly_name": name})

            if record["instance"] != base_topic:
                if record["instance"] not in (None, "unknown"):
                    self._add_event(now, base_topic, ieee, name, "moved", f"From {record['instance']}")
                    if _stack_of(record["instance"]) != _stack_of(base_topic):
                        fresh = _new_record(ieee, base_topic)
                        for key in Z2M_ONLY_FIELDS:
                            if key in fresh:
                                record[key] = fresh[key]
                            else:
                                record.pop(key, None)
                        self.endpoint_clusters.pop(ieee, None)
                        self.endpoint_io.pop(ieee, None)
                        self.addresses.pop(ieee, None)
                        self.exposed.pop(ieee, None)
                record["instance"] = base_topic
                changed = True

            if record["status"] != STATUS_ACTIVE:
                if record["availability"] is not None:
                    # Its online/offline state is from before it left: unknown until Zigbee2MQTT says again.
                    outages = record.get("outages") or []
                    if outages and not outages[-1].get("end"):
                        outages[-1]["end"] = now
                    record["availability"] = None
                    record["availability_since"] = None
                if record["status"] == STATUS_REMOVED and tracking_already:
                    self._add_event(
                        now, base_topic, ieee, name, "rejoined", f"Back in the {_list_label(base_topic)} device list"
                    )
                    if joins:
                        self._add_event(now, base_topic, ieee, name, "joined", "", notify=True)
                record["status"] = STATUS_ACTIVE
                record["removed_at"] = None
                self._setup_back(record)
                changed = True

            previous = _set_current_name(record, name, now)
            if previous is not None:
                changed = True
                if previous:
                    self._add_event(now, base_topic, ieee, name, "renamed", f"{previous} → {name}")

            definition = device.get("definition") if isinstance(device.get("definition"), dict) else {}
            interview_state = device.get("interview_state")
            if not interview_state:
                if device.get("interviewing"):
                    interview_state = "IN_PROGRESS"
                elif device.get("interview_completed"):
                    interview_state = "SUCCESSFUL"
                elif device.get("interview_completed") is False:
                    interview_state = "FAILED"
            exposes = definition.get("exposes")
            updates = {
                "type": _text(device.get("type")),
                "model": _text(definition.get("model")),
                "vendor": _text(definition.get("vendor")),
                "description": _text(definition.get("description")),
                "model_id": _text(device.get("model_id")),
                "manufacturer": _text(device.get("manufacturer")),
                "power_source": _text(device.get("power_source")),
                "software_build_id": _text(device.get("software_build_id")),
                "date_code": _text(device.get("date_code")),
                "supported": device.get("supported") if isinstance(device.get("supported"), bool) else None,
                "interview_state": _text(interview_state),
                "z2m_description": _text(device.get("description"), MAX_DETAIL),
                "features": _features(exposes) if isinstance(exposes, list) else [],
            }
            for key, value in updates.items():
                if value is None or value == []:
                    continue
                if record.get(key) != value:
                    if key == "model" and record.get(key):
                        self._add_event(now, base_topic, ieee, name, "model changed", f"{record[key]} → {value}")
                        record.pop("settings_drift", None)
                    if key == "software_build_id" and record.get(key):
                        # Device age view: when the firmware last changed (an update from anywhere).
                        record["firmware_changed"] = now
                        self._watch_settings(record, "firmware")
                    record[key] = value
                    changed = True
            address = _ping_address(device)
            if address:
                self.addresses[ieee] = address
            clusters = _endpoint_clusters(device)
            if clusters:
                self.endpoint_clusters[ieee] = clusters
            ep_io = _endpoint_io(device)
            if ep_io and ep_io != self.endpoint_io.get(ieee):
                self.endpoint_io[ieee] = ep_io
                self.revision += 1
            exposed = _exposed_properties(exposes) if not zha else set()
            if exposed:
                self.exposed[ieee] = exposed
            else:
                self.exposed.pop(ieee, None)
            model_key = _model_key(updates["vendor"] or record.get("vendor"), updates["model"] or record.get("model"))
            spec = _expose_spec(exposes) if not zha and model_key else {}
            if spec:
                model_specs = self.data.setdefault("model_specs", {})
                if model_specs.get(model_key) != spec:
                    model_specs[model_key] = spec
                    changed = True
            specs = _setting_specs(exposes) if not zha else {}
            if specs:
                self.setting_specs[ieee] = specs
            else:
                self.setting_specs.pop(ieee, None)
            moves = device_settings.kind(exposes) if specs else None
            if moves:
                self.setting_kinds[ieee] = moves
            else:
                self.setting_kinds.pop(ieee, None)
            power_specs = power_on.specs(exposes) if not zha else {}
            if power_specs.get("kind") or power_specs.get("settings"):
                self.power_on_specs[ieee] = power_specs
            else:
                self.power_on_specs.pop(ieee, None)
            if not zha and walk_test.fixed(exposes, updates["description"], updates["model"]):
                self.walk_fixed.add(ieee)
            else:
                self.walk_fixed.discard(ieee)
            alarms = safety_tests.signals(exposes) if not zha else {}
            if alarms:
                self.safety_signals[ieee] = alarms
            else:
                self.safety_signals.pop(ieee, None)
            somebody = motion_blind.signals(exposes) if not zha else {}
            if somebody:
                self.presence_signals[ieee] = somebody
            else:
                self.presence_signals.pop(ieee, None)
            pairable = stand_in.readings(exposes) if not zha else {}
            if pairable:
                self.stand_in_specs[ieee] = pairable
            else:
                self.stand_in_specs.pop(ieee, None)
            option_names = _option_names(definition.get("options")) if not zha else set()
            self.option_specs[ieee] = option_specs(definition.get("options")) if option_names else []
            if option_names:
                self.option_names[ieee] = option_names
            else:
                self.option_names.pop(ieee, None)
            if self._update_bindings(base_topic, record, device, name, now, tracking_already, present):
                changed = True
            if self._update_reportings(record, device):
                changed = True
            record["last_listed"] = now
            source = f"{_list_label(base_topic)} live"
            if source not in record["sources"]:
                record["sources"].append(source)

        # bridge/info may have come before this list made the record: take the options it held now.
        if not zha and self._config_devices.get(base_topic):
            self._remember_options({"devices": self._config_devices[base_topic]})
        for ieee, record in records.items():
            if (
                record["instance"] == base_topic
                and record["status"] == STATUS_ACTIVE
                and ieee not in listed
                and not record.get("paused")
            ):
                record["status"] = STATUS_REMOVED
                record["removed_at"] = now
                self._keep_setup(record)
                self._mesh_changed(base_topic, "removed", record)
                self._add_event(
                    now,
                    base_topic,
                    ieee,
                    record["friendly_name"],
                    "removed",
                    f"Gone from the {_list_label(base_topic)} device list",
                )
                if joins:
                    self._add_event(
                        now, base_topic, ieee, record["friendly_name"], "left", "Device left the network", notify=True
                    )
                changed = True

        self.names[base_topic] = names
        unlisted = self._unlisted_availability.pop(base_topic, {})
        for name, payload in unlisted.items():
            if name in names:
                self._handle_availability(base_topic, name, payload)
            elif name in waiting:
                self._unlisted_availability.setdefault(base_topic, {})[name] = payload
        self.lists_received.add(base_topic)
        if self.lists_received >= set(self.base_topics):
            self.lists_ready.set()
        self._changed(structural=changed)

    def _hold_shrinking_list(self, base_topic: str, listed: set[str], now: str) -> bool:
        """True when this device list would drop most of the network and hasn't been seen before.

        Anything on the broker can publish bridge/devices, so a list that empties the network has to
        arrive again at least SHRINK_HOLD_SECONDS later before devices are marked removed. Zigbee2MQTT
        republishes the list on every change and restart, so a real mass removal still lands. This
        stops a stray message or a quick burst; only broker ACLs stop someone determined.
        """
        active = {
            ieee
            for ieee, record in self.data["devices"].items()
            # Paused (frozen) devices are left out on purpose: they never count as going missing.
            if record["instance"] == base_topic and record["status"] == STATUS_ACTIVE and not record.get("paused")
        }
        gone = active - listed
        if len(active) < SHRINK_MIN_DEVICES or len(gone) * 2 <= len(active):
            self._held_list.pop(base_topic, None)
            return False
        key = frozenset(listed)
        held = self._held_list.get(base_topic)
        if held and held[0] == key:
            if time.time() - held[1] >= SHRINK_HOLD_SECONDS:
                self._held_list.pop(base_topic, None)
                return False
            return True
        self._held_list[base_topic] = (key, time.time())
        _LOGGER.warning(
            "%s: device list would remove %d of %d devices; waiting for Zigbee2MQTT to send it again",
            base_topic,
            len(gone),
            len(active),
        )
        self._add_event(
            now,
            base_topic,
            "network",
            "Network",
            "device list held",
            f"A device list without {len(gone)} of {len(active)} devices arrived; it is applied if it arrives again",
        )
        self._changed(structural=True)
        return True

    def _room_for_device(self, base_topic: str, from_event: bool = False) -> bool:
        """False when a new device record would go over the limits that keep made-up devices out."""
        if len(self.data["devices"]) >= MAX_DEVICES:
            self._warn_device_limit(f"{MAX_DEVICES} devices are stored already")
            return False
        if from_event:
            now = time.time()
            recent = [t for t in self._event_devices.get(base_topic, []) if now - t < 3600]
            if len(recent) >= MAX_EVENT_DEVICES:
                self._event_devices[base_topic] = recent
                self._warn_device_limit(f"{MAX_EVENT_DEVICES} new devices joined {base_topic} within an hour")
                return False
            self._event_devices[base_topic] = [*recent, now]
        return True

    def _warn_device_limit(self, reason: str) -> None:
        now = time.time()
        if now - self._device_limit_warned > 3600:
            self._device_limit_warned = now
            _LOGGER.warning("Not adding more devices: %s. Check what is publishing to the broker.", reason)

    def _handle_event(self, base_topic: str, payload: dict) -> None:
        event_type = payload.get("type")
        data = payload.get("data")
        if event_type not in EVENT_TYPES or not isinstance(data, dict):
            return
        ieee = _ieee(data.get("ieee_address"))
        if not ieee:
            return
        now = _now()
        name = _text(data.get("friendly_name"))
        record = self.data["devices"].get(ieee)
        if record is None:
            if not self._room_for_device(base_topic, from_event=True):
                return
            record = _new_record(ieee, base_topic)
            record["first_seen"] = now
            self.data["devices"][ieee] = record
            self._unforget(ieee)
        # What a device does on the network its record isn't on: only the pairing dialog follows it.
        elsewhere = self._on_other_side(base_topic, ieee)
        if not elsewhere:
            record["last_seen"] = _max_time(record["last_seen"], now)

        if (
            event_type in ("device_joined", "device_interview", "device_announce")
            and base_topic in self.pairing_sessions
        ):
            session = self.pairing_sessions[base_topic]
            if session.get("target") == ieee and session.get("active") and not session.get("rejoined"):
                session["rejoined"] = now
                via = session.get("via_name") or "the chosen router"
                self._add_event(
                    now, base_topic, ieee, name, "re-paired", f"Rejoined while pairing was open only through {via}"
                )
                self._mesh_changed(base_topic, "moved", record)
                self._changed(structural=True)
            if event_type != "device_announce" and ieee not in session["joined"]:
                session["joined"].append(ieee)
                self.revision += 1
            if ieee in session["joined"]:
                progress = session.setdefault("progress", {})
                step = _pairing_step(event_type, _text(data.get("status"), 40))
                # An announce after the interview (the device waking up) doesn't undo its result.
                if step and not (
                    step == "announced" and progress.get(ieee) in ("interviewing", "successful", "failed")
                ):
                    if progress.get(ieee) != step:
                        progress[ieee] = step
                        self.revision += 1
        if elsewhere:
            return
        if event_type != "device_leave":
            self._watch_settings(record, "restarted" if event_type == "device_announce" else "rejoined")
        if event_type == "device_announce":
            self._changed(structural=False)
            return
        if event_type == "device_joined":
            self._add_event(now, base_topic, ieee, name, "joined", "", notify=not self.walk_quiet(record))
        elif event_type == "device_leave":
            self._add_event(
                now, base_topic, ieee, name, "left", "Device left the network", notify=not self.walk_quiet(record)
            )
        elif event_type == "device_interview":
            status = _text(data.get("status"), 40) or "?"
            detail = ""
            definition = data.get("definition") if isinstance(data.get("definition"), dict) else {}
            # bridge/devices follows with the same state; setting it now lets the pairing dialog move on at once.
            if status in ("successful", "failed"):
                record["interview_state"] = status.upper()
            if status == "successful":
                self._mesh_changed(base_topic, "joined", record)
            if status == "successful" and definition:
                for key in ("model", "vendor", "description"):
                    if _text(definition.get(key)):
                        record[key] = _text(definition[key])
                exposes = definition.get("exposes")
                features = _features(exposes) if isinstance(exposes, list) else []
                if features:
                    record["features"] = features
                detail = f"{record.get('vendor') or ''} {record.get('model') or ''}".strip()
            self._add_event(now, base_topic, ieee, name, f"interview {status}", detail, notify=status == "failed")
        else:
            return
        self._changed(structural=True)

    def _settle(self, payload: dict) -> bool:
        """Hand an answer to the request that waits for it. False when none does."""
        transaction = payload.get("transaction")
        pending = self._pending.get(transaction) if isinstance(transaction, str) else None
        if pending is None:
            return False
        pending["result"] = payload
        pending["event"].set()
        return True

    def _answer_waiting(self, text: str) -> None:
        parsed = _loads(text)
        if isinstance(parsed, dict):
            self._settle(parsed)

    def _handle_response(self, base_topic: str, kind: str, payload: dict) -> None:
        transaction = payload.get("transaction")
        if self._settle(payload):
            pass
        elif kind == "networkmap" and str(transaction or "").startswith("z2mt-"):
            _LOGGER.info(
                "Routing scan on %s answered after the time limit (status %s); saved it",
                base_topic,
                _text(payload.get("status"), 40),
            )
        if kind == "networkmap":
            self._ingest_networkmap(base_topic, payload)
        elif kind == "permit_join" and payload.get("status") == "ok":
            data = payload.get("data") or {}
            device = _text(data.get("device"))
            if device and _permit_opening(data):
                for holder in (self.permit_meta.get(base_topic), self._permit_hint.get(base_topic)):
                    if holder is not None:
                        holder["device"] = device
                self.revision += 1
        elif kind == "device/unbind" and payload.get("status") == "ok":
            source = str((payload.get("data") or {}).get("from") or "")
            ieee = (
                self.names.get(base_topic, {}).get(source)
                or self.names.get(base_topic, {}).get(source.rsplit("/", 1)[0])
                or source.lower()
            )
            if ieee in self.data["devices"]:
                self._unbinds[ieee] = time.time()

    def _handle_availability(self, base_topic: str, name: str, payload: str) -> None:
        record = self._record_for(base_topic, name)
        if record is None:
            # Not in the device list (yet): keep the latest so the next list can apply it.
            pending = self._unlisted_availability.setdefault(base_topic, {})
            pending.pop(name, None)
            pending[name] = payload
            while len(pending) > MAX_UNLISTED_AVAILABILITY:
                del pending[next(iter(pending))]
            return
        self.messages.add(record["ieee"], "availability", payload.strip())
        state = payload.strip()
        if not state:
            # An empty message is someone deleting the retained topic: Zigbee2MQTT no longer
            # says anything about this device, so forget the old state instead of keeping it.
            if record["availability"] is not None:
                outages = record.get("outages") or []
                if outages and not outages[-1].get("end"):
                    outages[-1]["end"] = _now()
                record["availability"] = None
                record["availability_since"] = None
                self._changed(structural=True)
            return
        if state.startswith("{"):
            parsed = _loads(state)
            state = parsed.get("state", "") if isinstance(parsed, dict) else ""
        if state not in ("online", "offline"):
            return
        previous = record["availability"]
        if previous == state:
            if _stamp_offline_since(record):
                self._changed(structural=True)
            return
        now = _now()
        if state == "offline":
            self.metrics.open_unknown(record["ieee"])
            self._motion_unheard([record["ieee"]])
        record["availability"] = state
        record["availability_since"] = now
        outages = record.setdefault("outages", [])
        # Off duty: going offline is meant to happen, so it is no outage and not worth a line in the history.
        # The same while it is carried about in a walk test.
        off_duty = "off_duty" in record or self.walk_quiet(record)
        if state == "offline" and off_duty:
            pass
        elif state == "offline":
            if not outages or outages[-1].get("end"):
                outages.append({"start": now, "end": None})
                del outages[: max(0, len(outages) - MAX_OUTAGES)]
        elif outages and not outages[-1].get("end"):
            outages[-1]["end"] = now
        if off_duty:
            pass
        elif previous == "online" and state == "offline":
            self._add_event(now, base_topic, record["ieee"], name, "offline", "")
        elif previous == "offline" and state == "online":
            self._add_event(now, base_topic, record["ieee"], name, "online", "")
        # Only a router changes the routes of other devices when it goes or comes back.
        if previous and record.get("type") == "Router" and record["status"] == STATUS_ACTIVE:
            self._mesh_changed(base_topic, state, record)
        stored = record.get("stored")
        if isinstance(stored, dict):
            if state == "offline" and not stored.get("away"):
                stored["away"] = now
            elif state == "online" and stored.get("away") and self.options.get("storage_auto_resume", True):
                # Back up after being put away: monitoring starts again by itself.
                del record["stored"]
                self._add_event(now, base_topic, record["ieee"], name, "unstored", "came back online")
        self._changed(structural=True)

    def _heard_online(self, record: dict) -> bool:
        """Mark a device online that just sent a message while its availability is unknown.

        A device paired again after a removal starts with an unknown state, and Zigbee2MQTT only
        publishes one again when it changes: until then the device would show no state at all. Only
        where Zigbee2MQTT tracks its availability, so that it will also say when the device drops off."""
        if record.get("status") != STATUS_ACTIVE or _stack_of(record["instance"]) != "z2m":
            return False
        bridge = (self.data.get("bridges") or {}).get(record["instance"]) or {}
        timing = offline_timing(record, (bridge.get("info") or {}).get("availability"), self.options, time.time())
        if not timing or not timing["tracked"]:
            return False
        record["availability"] = "online"
        record["availability_since"] = _now()
        return True

    # --------------------------------------------------------------- commands

    def _handle_command(self, base_topic: str, rest: str, retained: bool, text: str = "") -> None:
        """A <name>/set (or <name>/set/<attribute>, <name>/<endpoint>/set) from anyone: HA, automations, scripts.

        Starts the clock for the device's reply. A burst of commands before the reply counts as one,
        timed from the first. A retained /set is an old message replayed by the broker, not a command.
        Devices Zigbee2MQTT already marks offline aren't timed: the offline check covers them.
        """
        topic = f"{base_topic}/{rest}"
        if not text.strip():
            # An empty /set is someone clearing a retained command, not a command.
            if self.retained_commands.pop(topic, None) is not None:
                self.revision += 1
            return
        rest = rest.replace("/request/set", "/set", 1)
        name = rest[: -len("/set")] if rest.endswith("/set") else rest.rsplit("/set/", 1)[0]
        if retained:
            self._remember_retained_command(topic, base_topic, name, text)
            return
        record = self._record_for(base_topic, name)
        if record is None and "/" in name:
            name = name.rsplit("/", 1)[0]
            record = self._record_for(base_topic, name)
        if record is None:
            self._note_group_command(base_topic, name, rest, text)
            return
        self._note_setting_command(record, rest, text)
        if self._follow:
            self._follow_skip({record["ieee"]})
        if record.get("status") == STATUS_ACTIVE and record.get("availability") != "offline":
            now = time.time()
            self.expire_commands(now)
            pending = self._commands.get(record["ieee"])
            if pending and now - pending[0] > COMMAND_BURST:
                # Still unanswered when the next command came: that one was missed.
                self.metrics.add_command(record["ieee"], None, now=pending[0])
                self.messages.settle(record["ieee"], pending[0], answered=False, now=now)
                pending = None
            expect = _expected_reply(rest, text)
            # Only asks for a reading the device already shows: any report would look like the reply,
            # so it can't be checked and isn't timed.
            if not _only_reported_values(expect, self._last_reported.get(record["ieee"])):
                # A burst is timed from its first command and answered by the state the last one asked for.
                self._commands[record["ieee"]] = (pending[0] if pending else now, expect)
        # Logged after the timing above, so settling the previous burst can't touch this command.
        self.messages.add(record["ieee"], "command", text.strip(), rest[len(name) + 1 :])

    def _remember_retained_command(self, topic: str, base_topic: str, name: str, text: str) -> None:
        """A retained /set: the broker replays it on every restart. Kept by name, since the broker may
        send it before Zigbee2MQTT's device list; which device it belongs to is looked up when needed."""
        if topic not in self.retained_commands and len(self.retained_commands) >= MAX_RETAINED_COMMANDS:
            return
        payload = text.strip()
        if len(payload) > RETAINED_COMMAND_PREVIEW:
            payload = payload[: RETAINED_COMMAND_PREVIEW - 1] + "…"
        previous = self.retained_commands.get(topic)
        if previous and previous["payload"] == payload:
            return
        self.retained_commands[topic] = {"base": base_topic, "name": name, "payload": payload, "seen": _now()}
        self.revision += 1

    def _retained_command_device(self, entry: dict) -> str | None:
        """The active device a retained /set is for, by its current name (or IEEE address), or None."""
        base_topic, name = entry["base"], entry["name"]
        record = self._record_for(base_topic, name)
        if record is None and "/" in name:
            # <name>/<endpoint>/set
            record = self._record_for(base_topic, name.rsplit("/", 1)[0])
        if record is None and IEEE_RE.fullmatch(name.lower()):
            # Zigbee2MQTT also takes a device's IEEE address in place of its name.
            found = self.data["devices"].get(name.lower())
            record = found if found and found.get("instance") == base_topic else None
        if record is None or record.get("status") != STATUS_ACTIVE:
            return None
        return record["ieee"]

    def retained_commands_of(self, ieee: str) -> list[str]:
        with self.lock:
            return sorted(
                topic for topic, entry in self.retained_commands.items() if self._retained_command_device(entry) == ieee
            )

    def forget_retained_commands(self, topics: list[str]) -> None:
        with self.lock:
            for topic in topics:
                self.retained_commands.pop(topic, None)
            self.revision += 1

    def _command_answered(self, ieee: str, state: Any) -> None:
        pending = self._commands.get(ieee)
        if pending is None:
            return
        start, expect = pending
        # Zigbee2MQTT repeats the device's whole state in every message, so a regular report would look
        # like a reply. Only a message showing the values the command asked for counts.
        if not _reply_matches(expect, state):
            return
        del self._commands[ieee]
        now = time.time()
        elapsed = now - start
        self.metrics.add_command(ieee, elapsed * 1000 if elapsed <= COMMAND_TIMEOUT else None, now=start)
        self.messages.settle(ieee, start, answered=elapsed <= COMMAND_TIMEOUT, now=now)

    def expire_commands(self, now: float | None = None) -> None:
        """Count commands still unanswered after COMMAND_TIMEOUT as missed."""
        now = now or time.time()
        with self.lock:
            for ieee, (start, _) in list(self._commands.items()):
                if now - start > COMMAND_TIMEOUT:
                    del self._commands[ieee]
                    self.metrics.add_command(ieee, None, now=start)
                    self.messages.settle(ieee, start, answered=False, now=now)

    def _note_recent(self, ieee: str) -> None:
        """Remember when a device really sent something, for the "offline but still talking" check."""
        self._recent.setdefault(ieee, deque(maxlen=MISMATCH_MESSAGES)).append(time.time())

    @staticmethod
    def _is_old_news(known: str | None, sent: str | None) -> bool:
        """Whether a message's last_seen (sent) is old and no newer than the one already known."""
        if not known or not sent or sent > known:
            return False
        return time.time() - datetime.fromisoformat(sent).timestamp() > REPLAY_AGE_SECONDS

    def _handle_state(
        self, base_topic: str, name: str, payload: str, retained: bool = False, rhythm: bool = True
    ) -> None:
        record = self._record_for(base_topic, name)
        if record is None:
            if payload[:1] == "{" and base_topic in self.mqtt_topics:
                self._handle_group_state(base_topic, name, _loads(payload))
            return
        self.messages.add(record["ieee"], "state", payload)
        parsed = None
        if payload[:1] == "{":
            parsed = _loads(payload)
        if self._commands:
            self._command_answered(record["ieee"], parsed)
        if not retained and isinstance(parsed, dict):
            reported = {key: parsed[key] for key in _REPORTED_TOLERANCE if _finite(parsed.get(key))}
            if reported:
                self._last_reported.setdefault(record["ieee"], {}).update(reported)
        if self._follow_reads and isinstance(parsed, dict) and not retained:
            self._note_follow_state(record["ieee"], parsed)
        if not isinstance(parsed, dict):
            if not retained:
                self._note_recent(record["ieee"])
            record["last_seen"] = _max_time(record["last_seen"], _now())
            self._changed(structural=False)
            return
        now = _now()
        ieee = record["ieee"]
        sent = self._to_utc_iso(parsed.get("last_seen"))
        # What the message changed, for the Reports tab. Zigbee2MQTT's own messages only: other sources send
        # a device's readings in pieces, so theirs are only counted.
        moved = None
        # A replay is a state the device didn't send now: a retained one the broker repeats on connect, or
        # Zigbee2MQTT publishing its cache again (when Home Assistant restarts, say), live but with the old
        # last_seen. A changed reading is always news: occupancy cleared by a timer keeps the old last_seen.
        replay = retained
        if not retained and _stack_of(base_topic) == "z2m":
            known, moved = report_pattern.compare(self._reported_values.get(ieee), parsed)
            self._reported_values[ieee] = known
            replay = not moved and self._is_old_news(record["last_seen"], sent)
        # An old last_seen, whatever changed: never the signal of a safety test.
        cached = replay or self._is_old_news(record["last_seen"] or sent, sent)
        seen = sent or now
        record["last_seen"] = _max_time(record["last_seen"], seen)
        structural = False
        if not replay and record["availability"] is None and self._heard_online(record):
            structural = True
        if not replay:
            self._note_recent(ieee)
            self.metrics.add_message(ieee, real=rhythm, limit=self._report_limits.get(ieee))
            if moved is not None:
                self.metrics.add_changes(ieee, moved)

        # Before the bookkeeping: a motion must reach its entity without a wait. A retained state can be years old.
        if not retained and self.data.get("stand_ins"):
            self.note_stand_in(record, parsed)

        lqi = parsed.get("linkquality")
        if _finite(lqi):
            record["lqi"] = lqi
            # Not while it is carried about: that is the signal of other rooms.
            if not self.note_walk(record, lqi, live=not cached):
                self.metrics.add_lqi(ieee, lqi)
                if not cached:
                    self.metrics.add_lqi_fine(ieee, lqi)

        if sources.protocol_of(base_topic) in ("wifi", "zwave", "bluetooth"):
            rssi = parsed.get("rssi")
            if _finite(rssi):
                record["rssi"] = rssi
                self.metrics.add_rssi(ieee, rssi)
            for key in ("ip", "update_available", "integration", "mac", "booted", "presence", "band"):
                if key in parsed and record.get(key) != parsed[key]:
                    record[key] = parsed[key] if isinstance(parsed[key], (str, bool)) else None
                    structural = True
            rate = parsed.get("link_rate")
            if _finite(rate) and record.get("link_rate") != rate:
                record["link_rate"] = rate

        # Impossible readings: the believable range of each checked reading, and when it wasn't believable.
        if self._note_odd_readings(record, parsed):
            structural = True
        # Zigbee2MQTT keeps every key a device ever sent in its cache and resends it with each message,
        # so a key the device's definition doesn't expose (an old "temperature" beside "device_temperature")
        # holds one value for ever. Readings only come from exposed keys once the device list says which.
        exposed = self.exposed.get(ieee) if _stack_of(base_topic) == "z2m" else None
        measured = parsed if exposed is None else {k: v for k, v in parsed.items() if k in exposed}
        # Hourly temperature and humidity, for the sensors-that-disagree check. A replayed state
        # isn't a new reading.
        if not replay:
            self._note_climate(ieee, measured)
            # A metering plug's running energy total (kWh), for the measured running cost.
            if _stack_of(base_topic) == "z2m" and "energy" in measured:
                self.metrics.add_energy(ieee, measured["energy"])

            self._note_battery_temp(record, measured)

            # How long a door stays open: Zigbee2MQTT sends contact false for open. A sensor put away or off
            # duty isn't on its door.
            if _stack_of(base_topic) == "z2m" and isinstance(measured.get("contact"), bool):
                if is_resting(record):
                    self.metrics.open_unknown(ieee)
                elif self.metrics.note_open(ieee, not measured["contact"]):
                    structural = True

        # Which keys a device sends, and how often: Zigbee2MQTT's payloads only. ZHA's updates come in
        # pieces (signal from the device list, battery from its sensor), which would look like changes.
        if _stack_of(base_topic) == "z2m":
            keys_state = record.get("payload_keys")
            if not isinstance(keys_state, dict):
                keys_state = record["payload_keys"] = {}
            added, removed = observe_payload_keys(keys_state, parsed.keys())
            sent_state = record.get("reporting_sent")
            if not isinstance(sent_state, dict):
                sent_state = record["reporting_sent"] = {}
            note_reporting_sent(sent_state, parsed, time.time())
            # Stuck measurements: Zigbee2MQTT republishes every cached reading with each message.
            # A replayed state isn't a new report.
            if not replay:
                watch = record.get("stuck_watch")
                if not isinstance(watch, dict):
                    watch = record["stuck_watch"] = {}
                if exposed is not None:
                    for key in [k for k in watch if k not in exposed]:
                        del watch[key]
                observe_stuck(watch, measured, time.time())
                if record.get("appliance"):
                    self._note_appliances(record, measured)
            if added or removed:
                self._payload_changed(base_topic, record, name, added, removed, now)
                structural = True
            if self._note_power_on(record, parsed):
                structural = True
            if self._note_safety(record, parsed, live=not retained and not cached):
                structural = True
            if not replay and self._note_motion(record, measured, live=not cached):
                structural = True
            # The device's own settings, remembered so a replacement can be given the same ones, and to list
            # those that changed by themselves.
            if self._note_settings(record, parsed):
                structural = True

        # ZHA readings carry the time ZHA heard them; a value replayed after a restart isn't new.
        reported = seen if _stack_of(base_topic) != "z2m" else now
        battery = parsed.get("battery")
        # A battery outside 0-100 % isn't a real level: kept out of the record and the battery estimates.
        if _finite(battery) and believable("battery", battery, self.options):
            if record.get("battery") != battery:
                structural = True
            record["battery"] = battery
            if self._replaced_since_reading(record):
                structural = True
            record["battery_reported"] = reported
            replaced_from = self.metrics.add_battery(ieee, battery)
            if replaced_from is not None and self._battery_jump(record, now[:10], replaced_from, battery):
                structural = True
        if isinstance(parsed.get("battery_low"), bool):
            if record.get("battery_low") != parsed["battery_low"]:
                structural = True
            record["battery_low"] = parsed["battery_low"]
            if self._replaced_since_reading(record):
                structural = True
            record["battery_reported"] = reported

        if self._note_update(record, parsed.get("update"), now):
            structural = True

        readings = record.setdefault("readings", {})
        if exposed is not None:
            for key in [k for k in readings if k not in exposed]:
                del readings[key]
                structural = True
        self._note_measures(readings, measured, seen)

        self._changed(structural=structural)

    def _note_update(self, record: dict, update: Any, now: str) -> bool:
        """Note the firmware state of a device. True when it changed."""
        if not isinstance(update, dict):
            return False
        where = (record["instance"], record["ieee"], record.get("friendly_name"))
        slim = {
            "state": _text(update.get("state"), 32),
            "installed_version": _version(update.get("installed_version")),
            "latest_version": _version(update.get("latest_version")),
        }
        if slim["state"] == "updating":
            slim["progress"] = update.get("progress") if _finite(update.get("progress")) else None
            slim["remaining"] = update.get("remaining") if _finite(update.get("remaining")) else None
        have, latest = slim["installed_version"], slim["latest_version"]
        if _finite(have) and _finite(latest) and have > 0 and latest > 0:
            if slim["state"] == "available" and latest < have:
                # The answer to "is there an older version?" (ota.py). That is no update.
                slim.update(state="idle", older=latest)
            elif slim["state"] == "idle" and latest > have:
                # A cancelled wait, or a restart in the middle of an update: the newer version is still there.
                slim["state"] = "available"
        previous = record.get("update") or {}
        if previous.get("state") == "updating" and slim["state"] == "idle" and "older" not in slim:
            self._add_event(now, *where, "firmware updated", f"Now on {slim['installed_version']}")
            record["firmware_changed"] = now
            self._watch_settings(record, "firmware")
        if slim == previous:
            return False
        # Back to "available" after an update that failed, or after a cancelled wait, is no new offer.
        failed = previous.get("state") in ("updating", "scheduled") and previous.get("latest_version") == latest
        if slim["state"] == "available" and previous.get("state") != "available" and not failed:
            detail = f"{slim['installed_version']} → {slim['latest_version']}"
            self._add_event(now, *where, "update available", detail)
        record["update"] = slim
        return True

    def _note_odd_readings(self, record: dict, payload: dict) -> bool:
        """Note the checked readings of a payload (odd_readings.py). True when one was impossible."""
        checked = [(key, payload[key]) for key in ODD_KEYS if _finite(payload.get(key))]
        if not checked:
            return False
        store = record.get("odd_readings")
        if not isinstance(store, dict):
            store = record["odd_readings"] = {}
        day = self._today().isoformat()
        impossible = False
        for key, value in checked:
            if note_odd_reading(store, key, value, self.options, time.time(), day):
                impossible = True
        return impossible

    @staticmethod
    def _note_measures(readings: dict, payload: dict, seen: str) -> None:
        """When each measurement last changed and how often it was repeated since, for the frozen check."""
        for key in MEASURE_KEYS:
            value = payload.get(key)
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                continue
            reading = readings.get(key)
            if reading is None or reading.get("value") != value:
                readings[key] = {"value": value, "changed_at": seen, "reports": 0}
            else:
                reading["reports"] = int(reading.get("reports", 0)) + 1

    def _handle_readings(self, base_topic: str, name: str, payload: dict, keys: set[str], when: str | None) -> None:
        """Readings from Home Assistant's entities (ZHA), for the same checks a Zigbee2MQTT message feeds."""
        record = self._record_for(base_topic, name)
        if record is None:
            return
        structural = self._note_odd_readings(record, payload)
        self._note_climate(record["ieee"], payload)
        watch = record.get("stuck_watch")
        if not isinstance(watch, dict):
            watch = record["stuck_watch"] = {}
        observe_stuck(watch, payload, time.time())
        readings = record.setdefault("readings", {})
        # A reading whose entity is gone or disabled would look frozen for ever.
        for key in [k for k in readings if k not in keys]:
            del readings[key]
            structural = True
        self._note_measures(readings, payload, self._to_utc_iso(when) or _now())
        self._changed(structural=structural)

    def _payload_changed(
        self, base_topic: str, record: dict, name: str, added: list[str], removed: list[str], now: str
    ) -> None:
        """Record a change in the keys a device sends: on the device (for Health) and in its logbook.
        Changes within a day of the last one are folded into it, so one firmware update is one entry."""
        ieee = record["ieee"]
        ts = time.time()
        last = record.get("payload_change")
        try:
            recent = bool(last) and ts - datetime.fromisoformat(last["at"]).timestamp() < PAYLOAD_MERGE_SECONDS
        except (KeyError, TypeError, ValueError):
            recent = False
        merged = merge_payload_change(last if recent else None, added, removed)
        entities = dict((last or {}).get("entities") or {}) if recent else {}
        known = self.ha_entities.get(ieee) or {}
        for key in removed:
            entity_id = known.get(f"{key}_{base_topic}")
            if entity_id:
                entities[key] = entity_id
        entities = {k: v for k, v in entities.items() if k in merged["removed"]}
        at = last["at"] if recent else now
        change = {**merged, "at": at, "entities": entities, "firmware": self._recent_firmware(ieee, ts)}
        record["payload_change"] = change if merged["added"] or merged["removed"] else None
        detail = describe_payload_change(merged["added"], merged["removed"])
        event = None
        if recent:
            event = next(
                (
                    e
                    for e in reversed(self.data["events"][-500:])
                    if e.get("ieee") == ieee and e.get("kind") == "payload changed" and e.get("time") == at
                ),
                None,
            )
        if event is None:
            self._add_event(now, base_topic, ieee, name, "payload changed", detail)
            event = self.data["events"][-1]
        event["detail"] = detail
        event["added"], event["removed"] = merged["added"], merged["removed"]
        if change["firmware"]:
            event["firmware"] = change["firmware"]

    def _recent_firmware(self, ieee: str, now: float, days: int = 7) -> str | None:
        """The version from the device's last firmware update in the past few days, if any."""
        since = datetime.fromtimestamp(now - days * 86400, tz=timezone.utc).isoformat(timespec="seconds")
        for event in reversed(self.data["events"]):
            if (event.get("time") or "") < since:
                break
            if event.get("ieee") == ieee and event.get("kind") == "firmware updated":
                detail = str(event.get("detail") or "")
                return _text(detail.removeprefix("Now on "), 40) if detail.startswith("Now on ") else None
        return None

    def entity_usage_wanted(self, max_age: float = USAGE_MAX_AGE) -> list[str]:
        """HA entities of keys a device recently stopped sending, not looked up in the last max_age seconds."""
        now = time.time()
        wanted = []
        with self.lock:
            for record in self.data["devices"].values():
                change = record.get("payload_change")
                if not change or record.get("status") != STATUS_ACTIVE:
                    continue
                try:
                    if now - datetime.fromisoformat(change["at"]).timestamp() > PAYLOAD_SHOW_DAYS * 86400:
                        continue
                except (KeyError, TypeError, ValueError):
                    continue
                wanted.extend(v for v in (change.get("entities") or {}).values() if isinstance(v, str))
            return [e for e in dict.fromkeys(wanted) if now - self._entity_usage_at.get(e, 0) >= max_age][:USAGE_LIMIT]

    def stuck_seed_wanted(self, limit: int = USAGE_LIMIT) -> dict[str, tuple[str, str]]:
        """Entity id -> (ieee, key) for watched readings not yet checked against HA's long-term statistics."""
        wanted: dict[str, tuple[str, str]] = {}
        with self.lock:
            for ieee, record in self.data["devices"].items():
                if record.get("status") != STATUS_ACTIVE:
                    continue
                known = self.ha_entities.get(ieee) or {}
                for key in stuck_unseeded(record.get("stuck_watch")):
                    entity_id = known.get(f"{key}_{record['instance']}")
                    if entity_id:
                        wanted[entity_id] = (ieee, key)
                        if len(wanted) >= limit:
                            return wanted
        return wanted

    def apply_stuck_seed(self, wanted: dict[str, tuple[str, str]], stats: dict[str, list[dict]]) -> None:
        """Learn from HA's daily statistics (see stuck.seed). An entity with no statistics is marked
        checked too, so it isn't asked again."""
        with self.lock:
            for entity_id, (ieee, key) in wanted.items():
                watch = (self.data["devices"].get(ieee) or {}).get("stuck_watch")
                entry = watch.get(key) if isinstance(watch, dict) else None
                if isinstance(entry, dict):
                    seed_stuck(entry, stats.get(entity_id) or [])
            self._changed(structural=True)

    def set_entity_usage(self, found: dict[str, dict], asked: list[str]) -> None:
        """Store what uses each asked entity. One missing from found (a failed lookup) keeps what was
        known and is asked again after USAGE_MAX_AGE."""
        now = time.time()
        with self.lock:
            for entity_id in asked:
                self._entity_usage_at[entity_id] = now
                if entity_id not in found:
                    continue
                usage = found[entity_id] or {}
                shown = {key: list(usage.get(key) or []) for key in ("automations", "scripts")}
                if self.entity_usage.get(entity_id) != shown:
                    self.entity_usage[entity_id] = shown
                    self.revision += 1

    def _payload_usage(self, record: dict) -> list[dict]:
        """For each key the device stopped sending: its HA entity and what uses it, when something does."""
        out = []
        for key, entity_id in sorted(((record.get("payload_change") or {}).get("entities") or {}).items()):
            usage = self.entity_usage.get(entity_id) or {}
            if usage.get("automations") or usage.get("scripts"):
                out.append({"key": key, "entity_id": entity_id, **usage})
        return out

    def _to_utc_iso(self, value: Any) -> str | None:
        if value in (None, ""):
            return None
        if isinstance(value, (int, float)):
            if not _finite(value) or value <= 0:
                return None
            seconds = value / 1000 if value > 1e11 else value
            try:
                return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat(timespec="seconds")
            except (OverflowError, OSError, ValueError):
                return None
        try:
            moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=self.local_tz)
        return moment.astimezone(timezone.utc).isoformat(timespec="seconds")

    def _add_event(
        self, when: str, base_topic: str, ieee: str, name: str | None, kind: str, detail: str, notify: bool = False
    ) -> None:
        event = {
            "time": when,
            "instance": base_topic,
            "ieee": ieee,
            "name": _text(name),
            "kind": kind,
            "detail": _text(str(detail or ""), MAX_DETAIL) or "",
        }
        events = self.data["events"]
        events.append(event)
        trim_events(events, fair=self.options.get("history_fair_share", True) is not False)
        self._note_repair_event(ieee, kind, when)
        if kind == "left" and self.asked_to_leave(ieee):
            return
        if notify and self.on_event and not (kind in ("joined", "left") and self.is_moving(ieee)):
            self.on_event(dict(event))
