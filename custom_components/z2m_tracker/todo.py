"""Home Assistant to-do lists: batteries to buy and maintenance due.

Ticking a battery item marks those batteries replaced; ticking a maintenance item marks that task done.
"""

from __future__ import annotations

import re

from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity, TodoListEntityFeature
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .batteries import describe_member, group_summary, recent_replacements, shopping_groups, stock_line
from .const import DOMAIN, SIGNAL_UPDATED, VERSION
from .maintenance import due_tasks, interval_text, recently_done
from .services import async_require_admin
from .tracker import TrackerAppError, Z2MTracker, markdown_safe

DONE_NOTE = "Ticked on the Home Assistant to-do list"
EXTRA_NOTE = "Added by hand. Tick it when you have bought them."


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_") or "unknown"


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([BatteryTodoList(entry, entry.runtime_data), MaintenanceTodoList(entry, entry.runtime_data)])


class BatteryTodoList(TodoListEntity):
    """One open item per battery type needed soon; recent replacements show as completed."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "batteries"
    _attr_supported_features = TodoListEntityFeature.UPDATE_TODO_ITEM

    def __init__(self, entry, tracker: Z2MTracker) -> None:
        self._tracker = tracker
        self.entity_id = "todo.z2m_tracker_batteries"
        self._attr_unique_id = f"{entry.entry_id}_battery_todo"
        # Devices ticked here, hidden until the integration next reads the app (which by then leaves them out).
        self._ticked: set[str] = set()
        self._ticked_data: dict | None = None
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Shepherd",
            entry_type=DeviceEntryType.SERVICE,
            sw_version=VERSION,
        )

    @property
    def available(self) -> bool:
        return self._tracker.available

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self._refresh))

    @callback
    def _refresh(self) -> None:
        self.async_write_ha_state()

    def _open_groups(self) -> dict[str, dict]:
        today = dt_util.now().date()
        if self._ticked and self._tracker.data is not self._ticked_data:
            self._ticked.clear()
        return {f"buy_{_slug(g['type'])}": g for g in shopping_groups(self._tracker.data, today, self._ticked)}

    def _extras(self) -> dict[str, int]:
        return getattr(self._tracker, "shopping_extras", None) or {}

    @property
    def todo_items(self) -> list[TodoItem]:
        today = dt_util.now().date()
        items = [
            TodoItem(
                summary=group_summary(group),
                uid=uid,
                status=TodoItemStatus.NEEDS_ACTION,
                due=group["due"],
                # Descriptions are markdown: device names must not add links or images.
                description=markdown_safe(stock_line(group) + ", ".join(describe_member(m) for m in group["devices"])),
            )
            for uid, group in sorted(self._open_groups().items(), key=lambda kv: (kv[1]["due"], kv[0]))
        ]
        # Batteries added through Assist: no device and no due date, only a type and a count.
        for btype, count in sorted(self._extras().items(), key=lambda kv: kv[0].lower()):
            items.append(
                TodoItem(
                    summary=f"{btype} × {count} to buy",
                    uid=f"extra_{_slug(btype)}",
                    status=TodoItemStatus.NEEDS_ACTION,
                    description=EXTRA_NOTE,
                )
            )
        for group in recent_replacements(self._tracker.data, today)[:10]:
            items.append(
                TodoItem(
                    summary=f"{group['type']} × {group['count']}",
                    uid=f"done_{group['date'].isoformat()}_{_slug(group['type'])}",
                    status=TodoItemStatus.COMPLETED,
                    description=markdown_safe(
                        f"{', '.join(sorted(group['names'], key=str.lower))}. Replaced {group['date'].day} {group['date']:%b}."
                    ),
                )
            )
        return items

    async def async_update_todo_item(self, item: TodoItem) -> None:
        # Ticking records battery changes in the app, an admin action like the battery_replaced action.
        await async_require_admin(self.hass, self._context.user_id if self._context else None)
        if item.uid and item.uid.startswith("done_"):
            if item.status == TodoItemStatus.NEEDS_ACTION:
                raise HomeAssistantError(
                    "To undo a battery replacement, remove it from the device in the Shepherd app."
                )
            return
        if item.uid and item.uid.startswith("extra_"):
            if item.status == TodoItemStatus.COMPLETED:
                for btype in [t for t in self._extras() if f"extra_{_slug(t)}" == item.uid]:
                    await self._tracker.async_remove_shopping_extra(btype)
            return
        group = self._open_groups().get(item.uid or "")
        if group is None:
            raise HomeAssistantError("That item is no longer on the list. It may already be done.")
        if item.status != TodoItemStatus.COMPLETED:
            return
        ieees = [d["ieee"] for d in group["devices"]]
        self._ticked_data = self._tracker.data
        self._ticked.update(ieees)
        try:
            await self._tracker.async_battery_replaced(ieees, note=DONE_NOTE)
        except TrackerAppError as err:
            self._ticked.difference_update(ieees)
            raise HomeAssistantError(f"Shepherd app error: {err}") from err
        finally:
            self.async_write_ha_state()


class MaintenanceTodoList(TodoListEntity):
    """Maintenance tasks overdue or due in the next 14 days; tasks done in the last 30 days show as completed."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "maintenance"
    _attr_supported_features = TodoListEntityFeature.UPDATE_TODO_ITEM

    def __init__(self, entry, tracker: Z2MTracker) -> None:
        self._tracker = tracker
        self.entity_id = "todo.z2m_tracker_maintenance"
        self._attr_unique_id = f"{entry.entry_id}_maintenance_todo"
        # Tasks ticked here, hidden until the integration next reads the app (which by then has a later due date).
        self._ticked: set[str] = set()
        self._ticked_data: dict | None = None
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Shepherd",
            entry_type=DeviceEntryType.SERVICE,
            sw_version=VERSION,
        )

    @property
    def available(self) -> bool:
        return self._tracker.available

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self._refresh))

    @callback
    def _refresh(self) -> None:
        self.async_write_ha_state()

    def _open(self) -> dict[str, dict]:
        if self._ticked and self._tracker.data is not self._ticked_data:
            self._ticked.clear()
        return {task["uid"]: task for task in due_tasks(self._tracker.data, dt_util.now().date(), self._ticked)}

    @property
    def todo_items(self) -> list[TodoItem]:
        today = dt_util.now().date()
        items = []
        for uid, task in self._open().items():
            last = f" Last done {task['last_done'].day} {task['last_done']:%b %Y}." if task["last_done"] else ""
            note = f" {task['note']}" if task.get("note") else ""
            items.append(
                TodoItem(
                    summary=f"{task['title']}: {task['name']}",
                    uid=uid,
                    status=TodoItemStatus.NEEDS_ACTION,
                    due=task["due"],
                    description=markdown_safe(f"{interval_text(task).capitalize()}.{last}{note}"),
                )
            )
        for task in recently_done(self._tracker.data, today)[:20]:
            items.append(
                TodoItem(
                    summary=f"{task['title']}: {task['name']}",
                    uid=f"done_{task['uid']}",
                    status=TodoItemStatus.COMPLETED,
                    description=markdown_safe(
                        f"Done {task['last_done'].day} {task['last_done']:%b}. Next due {task['due'].day} {task['due']:%b %Y}."
                    ),
                )
            )
        return items

    async def async_update_todo_item(self, item: TodoItem) -> None:
        # Ticking records the task as done in the app, an admin action like ticking a battery item.
        await async_require_admin(self.hass, self._context.user_id if self._context else None)
        if item.uid and item.uid.startswith("done_"):
            if item.status == TodoItemStatus.NEEDS_ACTION:
                raise HomeAssistantError(
                    "To change when a task was last done, edit it on the device in the Shepherd app."
                )
            return
        task = self._open().get(item.uid or "")
        if task is None:
            raise HomeAssistantError("That item is no longer on the list. It may already be done.")
        if item.status != TodoItemStatus.COMPLETED:
            return
        self._ticked_data = self._tracker.data
        self._ticked.add(task["uid"])
        try:
            await self._tracker.async_maintenance_done(task["ieee"], task["id"])
        except TrackerAppError as err:
            self._ticked.discard(task["uid"])
            raise HomeAssistantError(f"Shepherd app error: {err}") from err
        finally:
            self.async_write_ha_state()
