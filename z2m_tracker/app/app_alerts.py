"""Alerts: what gets sent, to whom, and the buttons on a notification.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import queue
import re
import threading
import time
from datetime import datetime

import alert_actions
import escalation
import outbound
import sources as source_registry
from app_replace import record_battery_replaced
from health import alert_title, event_title, notify_kinds
from main import (
    _LOGGER,
    CRITICAL_PUSH,
    EVENT_KEYS,
    MUTABLE_KINDS,
    NO_USAGE_KINDS,
    app_panel,
    home_assistant,
    options,
    places,
    tracker,
    usage_refresher,
    zha_devices,
)
from tracker_base import IEEE_RE
from tracker_base import _display_name as tracker_display_name
from zha import ZHA_INSTANCE

# -------------------------------------------------------------------- alerts


class Alerts:
    """Sends notifications for new issues and notable events, off the MQTT thread."""

    # Joined, left and interview notifications sent within EVENT_WINDOW seconds, at most. A network
    # being rebuilt stays under it; something publishing made-up join events can't flood a phone.
    EVENT_LIMIT = 20
    EVENT_WINDOW = 600

    def __init__(self) -> None:
        self.queue: queue.Queue = queue.Queue()
        self._event_times: list[float] = []
        threading.Thread(target=self._worker, name="alerts", daemon=True).start()

    def _event_flood(self) -> bool:
        """True when this event notification is one too many; the first one dropped is logged."""
        now = time.time()
        self._event_times = [t for t in self._event_times if now - t < self.EVENT_WINDOW]
        if len(self._event_times) >= self.EVENT_LIMIT:
            if len(self._event_times) == self.EVENT_LIMIT:
                _LOGGER.warning(
                    "More than %s join or leave notifications in %s minutes: the rest are not sent",
                    self.EVENT_LIMIT,
                    self.EVENT_WINDOW // 60,
                )
                self._event_times.append(now)
            return True
        self._event_times.append(now)
        return False

    def _worker(self) -> None:
        while True:
            job = self.queue.get()
            try:
                job()
            except Exception:  # noqa: BLE001 - never let a notification failure kill the worker
                _LOGGER.exception("Sending alert failed")

    def _send(
        self,
        key: str,
        kind: str,
        ieee: str,
        name: str,
        title: str,
        message: str,
        instance: str | None,
        critical: bool = False,
    ) -> None:
        data = {
            "key": key,
            "kind": kind,
            "ieee": ieee,
            "name": name,
            "title": title,
            "message": message,
            "network": instance,
        }
        push = None
        if critical:
            data["critical"] = True
            push = dict(CRITICAL_PUSH)
        if options.get("notify_service") and options.get("alert_actions", True):
            push = {**(push or {}), **self.phone_extras(key, kind, ieee)}
        _LOGGER.info("Alert: %s - %s", title, message)

        def job() -> None:
            nonlocal message
            # Say what the problem breaks: the automations, scripts and scenes that use the device.
            if ieee and kind not in NO_USAGE_KINDS:
                try:
                    usage_refresher.refresh([ieee])
                    line = tracker.usage_line(ieee)
                except Exception:  # noqa: BLE001 - the alert still goes out without the line
                    _LOGGER.exception("Looking up what uses %s failed", ieee)
                    line = None
                if line:
                    message = f"{message}\n\n{line}"
                    data["message"] = message
            # Each way out on its own: one that fails must not stop the others.
            steps = [lambda: places.publish(outbound.alert_event(data))]
            if options.get("fire_events", True):
                steps.append(lambda: home_assistant.fire_event("z2m_tracker_alert", data))
            if options.get("persistent_notifications"):
                note_id = f"z2m_tracker_{key.replace(':', '_')}"
                link = app_panel() if kind == "z2m_update" else None
                steps.append(lambda: home_assistant.persistent_notification(title, message, note_id, link))
            if options.get("notify_service"):
                steps.append(lambda: home_assistant.notify(options["notify_service"], title, message, push))
            for step in steps:
                try:
                    step()
                except Exception:  # noqa: BLE001 - the remaining channels still get the alert
                    _LOGGER.exception("Sending alert failed")

        self.queue.put(job)

    @staticmethod
    def buttons(kind: str, ieee: str) -> list[str]:
        """Buttons for one alert: none for network, group and event alerts, the digest or the test."""
        if kind not in MUTABLE_KINDS or not IEEE_RE.fullmatch(ieee or ""):
            return []
        with tracker.lock:
            record = tracker.data["devices"].get(ieee)
            if record is None:
                return []
            verbs = ["MUTE24"]
            if tracker.can_ping(record) is None:
                verbs.append("PING")
            if kind in alert_actions.BATTERY_KINDS and tracker.is_battery_device(record):
                verbs.append("BATTERY")
        return verbs

    def phone_extras(self, key: str, kind: str, ieee: str) -> dict:
        """Companion app data: buttons, a tag (a repeat of the same alert replaces the old one)
        and the page that opens on tap."""
        extras: dict = {"tag": "z2m_tracker_" + re.sub(r"[^A-Za-z0-9_]", "_", key)[:120]}
        panel = app_panel()
        if panel:
            url = f"{panel}/{ieee}" if IEEE_RE.fullmatch(ieee or "") else panel
            extras["url"] = url  # iOS
            extras["clickAction"] = url  # Android
        verbs = self.buttons(kind, ieee)
        if verbs:
            with tracker.lock:
                store = tracker.data.setdefault("alert_actions", {})
                extras["actions"] = alert_actions.issue(store, ieee, kind, verbs, time.time())
                tracker.dirty = True
        return extras

    def _dismiss(self, key: str) -> None:
        if options.get("persistent_notifications"):
            self.queue.put(lambda: home_assistant.dismiss_notification(f"z2m_tracker_{key.replace(':', '_')}"))

    @staticmethod
    def notify_set() -> set[str]:
        return notify_kinds(options)

    def rebaseline(self) -> None:
        """Treat issues that already exist as notified, so enabling a type doesn't flood."""
        enabled = self.notify_set()
        with tracker.lock:
            current = sorted(issue["key"] for issue in tracker.issues if issue["kind"] in enabled)
            dismissed = set(tracker.data.get("alerted") or []) - set(current)
            tracker.data["alerted"] = current
            tracker.dirty = True
        for key in dismissed:
            self._dismiss(key)

    def test(self) -> list[str]:
        channels = []
        if options.get("persistent_notifications"):
            channels.append("HA notification")
        if options.get("notify_service"):
            channels.append(options["notify_service"])
        if options.get("fire_events", True):
            channels.append("z2m_tracker_alert event")
        channels.extend(places.labels())
        self._send(
            "test",
            "test",
            "",
            "Shepherd",
            "Shepherd test",
            "Notifications from Shepherd are working.",
            None,
        )
        return channels

    def on_event(self, event: dict) -> None:
        kind = event["kind"]
        if EVENT_KEYS.get(kind) not in self.notify_set():
            return
        name = event.get("name") or event["ieee"]
        vendor = tracker._oui_vendor(event["ieee"]) or "unknown manufacturer"
        network = (
            source_registry.REGISTRY[source_registry.stack_of(event["instance"])].label
            if source_registry.via_ha(event["instance"])
            else event["instance"]
        )
        messages = {
            "joined": f"{name} joined the {network} network (radio by {vendor}). If you weren't pairing anything, check it in Shepherd.",
            "left": f"{name} left the {network} network.",
            "interview failed": f"{name} joined but its interview failed, so Zigbee2MQTT can't identify it.",
        }
        title = event_title(kind, event.get("instance"))
        if tracker.alerts_paused():
            # Events happen once, so there is nothing to send when the pause ends: drop it.
            _LOGGER.info("Alerts paused, not sent: %s - %s", title, messages.get(kind, ""))
            return
        if self._event_flood():
            return
        critical = tracker.is_critical(event["ieee"])
        message = messages.get(kind, event.get("detail") or "")
        if not critical and tracker.hold_event(title, message):
            _LOGGER.info("Quiet hours, held for the digest: %s - %s", title, message)
            return
        self._send(
            f"event:{kind}:{event['ieee']}:{event['time']}",
            kind,
            event["ieee"],
            name,
            f"Critical: {title}" if critical else title,
            message,
            event.get("instance"),
            critical,
        )

    def check(self) -> None:
        issues, _ = tracker.evaluate_health()
        if tracker.alerts_paused():
            # Leave "alerted" alone, so issues found during the pause still count as new when it ends.
            # Issues that clear before then are never sent; notifications already shown stay up.
            return
        plan = tracker.plan_alerts(issues, self.notify_set())
        if plan["first"]:
            _LOGGER.info("Alerts initialised with existing issues (not notified)")
            return
        for issue in plan["send"]:
            critical = bool(issue.get("critical"))
            self._send(
                issue["key"],
                issue["kind"],
                issue["ieee"],
                issue["name"],
                issue.get("notify_title") or alert_title(issue),
                issue.get("notify_message") or issue["detail"],
                issue.get("instance"),
                critical,
            )
        for key in plan["dismiss"]:
            self._dismiss(key)
        if plan["digest"]:
            title, message = plan["digest"]
            self._send("digest", "digest", "", "Shepherd", title, message, None)
        self.escalate(issues, plan["send"])

    def z2m_update(self) -> None:
        """Say once that a waiting Zigbee2MQTT update changes this home (z2m_update.py). During a pause or quiet
        hours nothing is marked as told, so it goes out afterwards if the update still waits."""
        for key in tracker.z2m_notices_over():
            self._dismiss(key)
        if not options.get("alerts_enabled", True) or tracker.alerts_paused() or tracker.in_quiet_hours():
            return
        for key, title, message in tracker.z2m_update_notices():
            self._send(key, "z2m_update", "", "Zigbee2MQTT", title, message, key.split(":", 1)[1])

    def escalate(self, issues: list[dict], sent: list[dict]) -> None:
        """Record the alerts just sent, and send unanswered ones again to the second service (escalation.py)."""
        conf = escalation.settings(options)
        now = time.time()
        enabled = self.notify_set()
        current = {issue["key"]: issue for issue in issues if issue["kind"] in enabled}
        with tracker.lock:
            store = escalation.clean(tracker.data.get("escalation"))
            before = len(store)
            if conf is None:
                # Off: nothing waits, so turning it on later doesn't escalate old alerts at once.
                store.clear()
                due = []
            else:
                escalation.track(store, sent, now, conf["critical_only"])
                due = escalation.due(store, current, now, conf["seconds"], tracker.in_quiet_hours(now))
            if due or store or before:
                tracker.data["escalation"] = store
                tracker.dirty = True
        for issue, waited in due:
            title, message = escalation.message(issue, alert_title(issue), waited)
            self._escalate(conf["service"], issue, title, message)

    def _escalate(self, service: str, issue: dict, title: str, message: str) -> None:
        key, kind, ieee = issue["key"], issue["kind"], issue.get("ieee") or ""
        push = dict(CRITICAL_PUSH) if issue.get("critical") else {}
        if options.get("alert_actions", True):
            push.update(self.phone_extras(key, kind, ieee))
        push["tag"] = "z2m_tracker_escalated_" + re.sub(r"[^A-Za-z0-9_]", "_", key)[:110]
        _LOGGER.info("Escalated to %s: %s - %s", service, title, message)
        data = {"key": key, "kind": kind, "ieee": ieee, "name": issue.get("name"), "title": title}
        data.update(message=message, network=issue.get("instance"), escalated=True, service=service)

        def job() -> None:
            places.publish(outbound.alert_event({**data, "critical": bool(issue.get("critical"))}))
            if options.get("fire_events", True):
                home_assistant.fire_event("z2m_tracker_alert", data)
            home_assistant.notify(service, title, message, push)

        self.queue.put(job)


def acknowledge_alerts(ieee: str) -> None:
    """Someone answered the device's alert (pinged it, or pressed a button on a phone alert): no escalation."""
    with tracker.lock:
        store = tracker.data.get("escalation")
        if isinstance(store, dict) and escalation.acknowledge(store, ieee):
            tracker.dirty = True


alerts = Alerts()
tracker.on_event = alerts.on_event


def on_notification_action(data: dict) -> None:
    """A button on a phone alert was pressed (HA's mobile_app_notification_action event).
    Runs on the websocket thread: check the press here, do the work on its own thread."""
    with tracker.lock:
        store = tracker.data.get("alert_actions")
        claimed = alert_actions.claim(store, data.get("action"), time.time()) if isinstance(store, dict) else None
        if claimed:
            tracker.dirty = True
    if claimed is None:
        if str(data.get("action") or "").startswith(alert_actions.PREFIX):
            _LOGGER.warning("Ignored a notification button that is unknown, expired or already used")
        return
    threading.Thread(target=run_notification_action, args=claimed, name="alert-action", daemon=True).start()


def run_notification_action(verb: str, ieee: str, kind: str) -> None:
    acknowledge_alerts(ieee)
    with tracker.lock:
        record = tracker.data["devices"].get(ieee)
        name = (tracker_display_name(record) if record else None) or ieee
    if verb == "MUTE24":
        if kind in MUTABLE_KINDS and tracker.set_muted(ieee, kind, True, 1):
            _LOGGER.info("Muted %s on %s for 24 h from a phone alert", kind, name)
    elif verb == "PING":
        result = zha_devices.ping(ieee) if tracker.instance_of(ieee) == ZHA_INSTANCE else tracker.ping(ieee)
        if result.get("ok"):
            message = f"{name} answered the ping in {result['ms']} ms."
        elif result.get("timeout"):
            message = f"{name} didn't answer the ping within {result.get('seconds')} s."
        else:
            message = f"Couldn't ping {name}: {result.get('error')}"
        _LOGGER.info("Ping from a phone alert: %s", message)
        if options.get("notify_service"):
            tag = "z2m_tracker_ping_" + ieee
            alerts.queue.put(
                lambda: home_assistant.notify(options["notify_service"], "Zigbee ping", message, {"tag": tag})
            )
    elif verb == "BATTERY":
        if kind in alert_actions.BATTERY_KINDS:
            today = datetime.now(tracker.local_tz).date().isoformat()
            if record_battery_replaced(ieee, today, "Phone notification", ""):
                _LOGGER.info("Battery replaced on %s, from a phone alert", name)
