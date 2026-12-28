"""The weekly and daily summary notifications.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import daily_summary
import outbound
import sources as source_registry
from app_alerts import alerts
from health import nested
from main import _LOGGER, base_topics, home_assistant, options, places, tracker
from tracker_base import shopping_text


def weekly_summary_text() -> tuple[str, str]:
    now = time.time()
    week_ago = datetime.fromtimestamp(now - 7 * 86400, tz=timezone.utc).isoformat(timespec="seconds")
    with tracker.lock:
        keys = {i["key"] for i in tracker.issues}
        issues = [i for i in tracker.issues if i["severity"] == "warning" and not nested(i, keys)]
        events = [e for e in tracker.data["events"] if (e.get("time") or "") >= week_ago]
        active = sum(
            1
            for r in tracker.data["devices"].values()
            if r["status"] == "active" and r.get("type") != "Coordinator" and not tracker.is_frozen(r)
        )
    shopping = tracker.battery_shopping(60)
    joined = sorted({e.get("name") or e["ieee"] for e in events if e["kind"] in ("added", "joined")})
    removed = sorted({e.get("name") or e["ieee"] for e in events if e["kind"] == "removed"})
    lines = [f"{active} active devices."]
    if issues:
        lines.append(
            f"Needs attention ({len(issues)}): "
            + "; ".join(f"{i['name']} ({i['label'].lower()})" for i in issues[:8])
            + ("…" if len(issues) > 8 else "")
        )
    else:
        lines.append("Nothing needs attention.")
    if shopping:
        lines.append(shopping_text(shopping, 60))
    if joined:
        lines.append("New this week: " + ", ".join(joined[:6]) + ".")
    if removed:
        lines.append("Removed this week: " + ", ".join(removed[:6]) + ".")
    with tracker.lock:
        for bt, bridge in (tracker.data.get("bridges") or {}).items():
            if bt not in base_topics:
                continue  # a network the app no longer listens to
            outages = [o for o in bridge.get("outages", []) if (o.get("start") or "") >= week_ago]
            if outages:
                net = source_registry.label(bt)
                lines.append(
                    f"{net} network went offline {len(outages)} time{'s' if len(outages) != 1 else ''} this week."
                )
    if goals := tracker.goals_line():
        lines.append(goals)
    title = f"Shepherd weekly summary: {len(issues)} need attention" if issues else "Shepherd weekly summary: all good"
    return title, "\n".join(lines)


def send_weekly_summary() -> dict:
    title, message = weekly_summary_text()
    _LOGGER.info("Weekly summary: %s", title)

    def job() -> None:
        if options.get("fire_events", True):
            home_assistant.fire_event("z2m_tracker_summary", {"title": title, "message": message})
        if options.get("alerts_enabled", True):
            places.publish(outbound.summary_event(title, message))
            if options.get("persistent_notifications"):
                home_assistant.persistent_notification(title, message, "z2m_tracker_weekly")
            if options.get("notify_service"):
                home_assistant.notify(options["notify_service"], title, message)

    alerts.queue.put(job)
    return {"title": title, "message": message}


def send_daily_summary(day: str | None = None, quiet: bool = False) -> dict:
    """Send today's daily summary. With `day` (the scheduler), remember what it listed so tomorrow's
    can say what's new and what cleared; `quiet` only remembers (the weekly summary goes out instead).
    Without `day` (Send one now) nothing is remembered. Returns {"title", "message"}; both empty when
    there was nothing to say."""
    with tracker.lock:
        now_open = daily_summary.snapshot(tracker.issues)
        before = daily_summary.clean_state(tracker.data.get("daily_summary"))["open"]
        if day:
            tracker.data["daily_summary"] = {"sent": day, "open": now_open}
            tracker.dirty = True
    if quiet:
        return {"title": "", "message": ""}
    # Problems someone took on whose reminder day has come: listed once, in the scheduled summary.
    waiting = list(tracker.waiting_on(mark=bool(day)).values())
    shopping = tracker.battery_shopping(60)
    built = daily_summary.build(now_open, before, shopping_text(shopping, 60) if shopping else "", waiting)
    if not built:
        _LOGGER.info("Daily summary: nothing to say")
        return {"title": "", "message": ""}
    title, message = built
    _LOGGER.info("Daily summary: %s", title)

    def job() -> None:
        if options.get("fire_events", True):
            home_assistant.fire_event("z2m_tracker_summary", {"title": title, "message": message, "daily": True})
        if options.get("alerts_enabled", True):
            places.publish(outbound.summary_event(title, message))
            if options.get("persistent_notifications"):
                home_assistant.persistent_notification(title, message, "z2m_tracker_daily")
            if options.get("notify_service"):
                home_assistant.notify(options["notify_service"], title, message)

    alerts.queue.put(job)
    return {"title": title, "message": message}
