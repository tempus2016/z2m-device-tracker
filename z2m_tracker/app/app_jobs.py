"""Jobs the scheduler and the routes start: routing scans, router pings and the Home Assistant lookups.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

import threading
import time

import off_duty
import z2m_update
from main import (
    _LOGGER,
    STANDALONE,
    community,
    home_assistant,
    metrics,
    mqtt_status,
    options,
    ping_lock,
    scan_lock,
    stack,
    stop_event,
    tracker,
    zha_control,
)
from stuck import SEED_DAYS as STUCK_SEED_DAYS
from tracker_base import _now
from z2m_releases import NEWS
from zha import ZHA_INSTANCE

# ------------------------------------------------------------------ threads


def networkmap_timeout() -> int:
    """Seconds to wait for Zigbee2MQTT's routing scan answer. Large meshes can take over 20 minutes."""
    try:
        minutes = int(options.get("networkmap_timeout_minutes", 60))
    except (TypeError, ValueError):
        minutes = 60
    return min(max(minutes, 5), 240) * 60


def _scan(topic: str, cause: dict | None = None) -> dict:
    if topic == ZHA_INSTANCE:
        return zha_control.scan(networkmap_timeout(), cause)
    return tracker.scan_networkmap(topic, timeout=networkmap_timeout(), cause=cause)


def run_networkmap(
    instance: str | None = None, causes: list[tuple[str, dict]] | None = None, zha: bool = False
) -> bool:
    """Start a routing scan on its own thread. False if one is running. `causes` lists the networks
    to scan after a change, one after the other, each with the change that set it off. Without either,
    every Zigbee2MQTT network, and ZHA's too with `zha` (the nightly scan leaves it to ZHA's own scans)."""
    if not scan_lock.acquire(blocking=False):
        return False

    def job() -> None:
        try:
            for topic, cause in causes or []:
                _LOGGER.info("Routing scan started (%s, after %s %s)", topic, cause.get("name"), cause.get("kind"))
                result = _scan(topic, cause)
                _LOGGER.info("Routing scan finished: %s", result)
            if causes:
                return
            _LOGGER.info("Routing scan started (%s)", instance or "all networks")
            topics = [instance] if instance else (tracker.scan_topics if zha else tracker.mqtt_topics)
            result = {}
            for topic in topics:
                result |= _scan(topic)
            _LOGGER.info("Routing scan finished: %s", result)
        except Exception:  # noqa: BLE001 - scans are best effort
            _LOGGER.exception("Routing scan failed")
        finally:
            scan_lock.release()

    threading.Thread(target=job, name="networkmap", daemon=True).start()
    return True


def run_change_scans(now: float) -> None:
    """Scan after a change: one routing scan 30 minutes after the mesh last changed (scan_after_change.py)."""
    if not tracker.scan_topics or (stack == "z2m" and not mqtt_status.connected):
        return
    due = tracker.change_scans_due(
        now,
        enabled=bool(options.get("scan_after_change", True)),
        # The schedule is Zigbee2MQTT's: with ZHA only it isn't on the page.
        scans_off=stack == "z2m" and int(options.get("networkmap_hour", -1)) < 0,
        running=scan_lock.locked(),
    )
    if due:
        run_networkmap(causes=due)


def run_router_pings() -> bool:
    if not ping_lock.acquire(blocking=False):
        return False

    def job() -> None:
        try:
            # Don't overlap a routing scan that's still running: wait as long as the scan may take.
            if scan_lock.acquire(timeout=networkmap_timeout() + 60):
                scan_lock.release()
            _LOGGER.info("Nightly router ping started")
            result = tracker.ping_routers(stop_event.wait)
            metrics.save()
            _LOGGER.info("Nightly router ping finished: %s", result)
        except Exception:  # noqa: BLE001 - pings are best effort
            _LOGGER.exception("Nightly router ping failed")
        finally:
            ping_lock.release()

    threading.Thread(target=job, name="router-ping", daemon=True).start()
    return True


def refresh_home_assistant() -> None:
    try:
        home_assistant.refresh()
        with tracker.lock:
            tracker.ha_device_ids = dict(home_assistant.device_ids)
            tracker.ha_identify = dict(home_assistant.identify)
            tracker.ha_battery = dict(home_assistant.battery)
            tracker.bt_areas = dict(home_assistant.address_areas)
            tracker.coordinator_candidates = list(home_assistant.coordinator_candidates)
            tracker.adapter_candidates = list(home_assistant.adapter_candidates)
            for ieee, found in home_assistant.entities.items():
                tracker.ha_entities.setdefault(ieee, {}).update(found)
            for ieee, record in tracker.data["devices"].items():
                if ieee in home_assistant.device_ids:
                    record["area"] = home_assistant.areas.get(ieee)
                    record["ha_name"] = home_assistant.names.get(ieee)
            tracker._changed(structural=True)
        _LOGGER.info(
            "Linked %d HA devices, %d with Battery Notes", len(home_assistant.device_ids), len(home_assistant.battery)
        )
    except Exception:  # noqa: BLE001 - HA lookups are optional
        _LOGGER.exception("Reading Home Assistant registries failed")


def refresh_off_duty() -> None:
    """Which devices the Off Duty integration has off on purpose. Without it, none are."""
    try:
        answer = off_duty.parse(home_assistant.render(off_duty.TEMPLATE), _now())
        if answer is not None:
            tracker.set_off_duty(*answer)
    except Exception:  # noqa: BLE001 - optional, tried again in a minute
        _LOGGER.exception("Reading Off Duty's devices failed")


z2m_update_lock = threading.Lock()
z2m_apps: dict[str, list[dict] | None] = {"found": None}


def check_z2m_update() -> None:
    """Whether a newer Zigbee2MQTT is waiting, for the card that says what it changes (z2m_update.py)."""
    if not z2m_update_lock.acquire(blocking=False):
        return
    try:
        if home_assistant.available:
            found = z2m_update.parse(home_assistant.render(z2m_update.TEMPLATE))
            if found is not None:
                z2m_apps["found"] = found
        apps = z2m_apps["found"]
        if apps is None:
            if not STANDALONE:
                # Home Assistant is still starting: its update notices come in a moment.
                return
            apps = []
        tracker.set_z2m_updates(apps, NEWS.keep(*tracker.z2m_notes_wanted(apps)))
        from app_alerts import alerts  # app_alerts loads this module first

        alerts.z2m_update()
    except Exception:  # noqa: BLE001 - optional, tried again in a minute
        _LOGGER.exception("Checking for a Zigbee2MQTT update failed")
    finally:
        z2m_update_lock.release()


def refresh_leftovers(usage: bool = False) -> list[dict] | None:
    """Re-read Zigbee2MQTT devices left behind in HA. None until it can be answered."""
    ready, known = tracker.leftover_context()
    if not ready or not home_assistant.available:
        return None
    found = home_assistant.leftovers(known, usage=usage)
    tracker.set_ha_leftovers(found)
    return found


def last_name_change() -> str | None:
    """Time of the latest rename or removal, which can leave retained topics behind."""
    with tracker.lock:
        events = tracker.data["events"][-200:]
        return next((e.get("time") for e in reversed(events) if e.get("kind") in ("renamed", "removed")), None)


entity_usage_lock = threading.Lock()


def refresh_entity_usage(entity_ids: list[str]) -> None:
    """Look up what uses the entities of keys a device stopped sending. One lookup at a time."""
    if not entity_usage_lock.acquire(blocking=False):
        return
    try:
        found = home_assistant.entity_usage(entity_ids)
    except Exception as err:  # noqa: BLE001 - tried again after USAGE_MAX_AGE
        _LOGGER.warning("Looking up what uses %d entities in Home Assistant failed: %s", len(entity_ids), err)
        found = {}
    finally:
        entity_usage_lock.release()
    tracker.set_entity_usage(found, entity_ids)


stuck_seed_lock = threading.Lock()


def seed_stuck_history(wanted: dict[str, tuple[str, str]]) -> None:
    """Read HA's long-term statistics for newly watched readings, so the stuck measurement check knows
    which ones used to change (and since when one has been flat) without weeks of learning first."""
    if not stuck_seed_lock.acquire(blocking=False):
        return
    try:
        stats = home_assistant.daily_statistics(list(wanted), STUCK_SEED_DAYS)
    except Exception as err:  # noqa: BLE001 - tried again on the next round
        _LOGGER.warning("Reading long-term statistics for %d entities from Home Assistant failed: %s", len(wanted), err)
        return
    finally:
        stuck_seed_lock.release()
    tracker.apply_stuck_seed(wanted, stats)
    _LOGGER.info("Read long-term statistics for %d readings (%d had some)", len(wanted), len(stats))


coordinator_temp_lock = threading.Lock()


def read_states(entity_ids: list[str]) -> dict:
    """entity id -> Home Assistant state (None when it can't be read)."""
    return {entity_id: home_assistant._request("GET", f"/states/{entity_id}") for entity_id in entity_ids}


def poll_coordinator_temps() -> None:
    """Read each network's coordinator temperature sensors (coordinator_temp.py) and its adapter's other
    entities (adapter_info.py) from Home Assistant."""
    if not coordinator_temp_lock.acquire(blocking=False):
        return
    try:
        wanted = tracker.coordinator_temp_wanted()
        ids = sorted({e for want in wanted.values() for e in (want["main"], want.get("radio")) if e})
        adapters = tracker.adapters_wanted()
        more = {e for found in (adapters or {}).values() for e in found["entities"].values()}
        states = read_states(sorted({*ids, *more}))
        tracker.record_coordinator_temps(wanted, states)
        tracker.record_adapters(adapters, states)
    finally:
        coordinator_temp_lock.release()


community_lock = threading.Lock()


def fetch_community() -> None:
    """Daily refresh of the community ratings from GitHub; a new file re-runs the health checks."""
    if not community_lock.acquire(blocking=False):
        return
    try:
        if community.fetch(time.time()):
            _LOGGER.info("Community ratings updated (%s, %d models)", community.updated, len(community.data["models"]))
            tracker.evaluate_health()
            with tracker.lock:
                tracker._changed(structural=True)
        elif community.fetch_error:
            _LOGGER.info("Couldn't fetch the community ratings (%s); trying again in an hour", community.fetch_error)
    finally:
        community_lock.release()
