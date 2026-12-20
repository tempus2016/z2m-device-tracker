"""Ask Shepherd through Assist.

Two routes lead to the same answers (speech.py builds them):

- Intents, registered with Home Assistant's intent helper. AI conversation agents get them as
  tools: through llm.py from Home Assistant 2026.8, on their own before that.
- English sentences for the built-in agent, registered the way a sentence trigger registers its
  own, so nobody has to copy a custom_sentences file.

Three change something: ShepherdBatteryReplaced, ShepherdMuteDevice (through the mute_device
action, always for a set time) and ShepherdAddBatteryToShoppingList. Like the actions they are for
administrators (a voice satellite has no user and passes, as an automation does). An AI agent is
told to ask the user first; a device is only ever the one its name fits, never a guess.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import voluptuous as vol
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import intent

from .batteries import MAX_EXTRA_ADD, MAX_TYPE_LENGTH
from .const import DOMAIN
from .services import async_require_admin
from .speech import (
    ADD_BATTERY_ADMIN_ONLY,
    ADMIN_ONLY,
    APP_UNREACHABLE,
    INCIDENT_HOURS,
    INTENT_ADD_BATTERY,
    INTENT_BATTERIES_DUE,
    INTENT_BATTERY_REPLACED,
    INTENT_DEVICE_STATUS,
    INTENT_INCIDENTS,
    INTENT_MAP_ADVICE,
    INTENT_MUTE_DEVICE,
    INTENT_NETWORK_SCORE,
    INTENT_OFFLINE,
    INTENT_PROBLEMS,
    MAX_INCIDENT_HOURS,
    MAX_MUTE_HOURS,
    MUTE_ADMIN_ONLY,
    MUTE_HOURS,
    NO_BATTERY_LIST,
    NO_BATTERY_TYPE,
    NO_MUTE_TIME,
    NOT_LOADED,
    SENTENCES,
    batteries_speech,
    battery_added_speech,
    battery_replace_failed_speech,
    battery_replaced_speech,
    device_from_question,
    device_speech,
    device_status_sentences,
    incidents_speech,
    map_advice_speech,
    match_device,
    mute_failed_speech,
    muted_speech,
    no_match_speech,
    offline_speech,
    problems_speech,
    score_speech,
)
from .tracker import TrackerAppError, Z2MTracker

_LOGGER = logging.getLogger(__name__)

SLOT_DEVICE = "device"
# Optional, so an agent that leaves the name out is asked for it instead of getting an error.
DEVICE_SLOT = {vol.Optional(SLOT_DEVICE, description="The device's name as Shepherd shows it"): cv.string}
SLOT_HOURS = "hours"
SLOT_BATTERY_TYPE = "battery_type"
SLOT_COUNT = "count"
# What each intent takes besides nothing. Every value is checked and bounded before it is used; the
# ones a change needs are optional here too, so a missing one gets a question back, not an error.
SLOTS: dict[str, dict] = {
    INTENT_DEVICE_STATUS: DEVICE_SLOT,
    INTENT_BATTERY_REPLACED: DEVICE_SLOT,
    INTENT_INCIDENTS: {
        vol.Optional(
            SLOT_HOURS, description=f"How many hours back to look, 1 to {MAX_INCIDENT_HOURS}. Default {INCIDENT_HOURS}"
        ): vol.All(vol.Coerce(int), vol.Range(min=1, max=MAX_INCIDENT_HOURS)),
    },
    INTENT_MAP_ADVICE: {
        vol.Optional(SLOT_DEVICE, description="A device's name, for the advice about that device only"): cv.string,
    },
    INTENT_MUTE_DEVICE: {
        **DEVICE_SLOT,
        vol.Optional(
            SLOT_HOURS, description=f"How long to mute it, in whole hours, 1 to {MAX_MUTE_HOURS} (30 days)"
        ): vol.All(vol.Coerce(int), vol.Range(min=1, max=MAX_MUTE_HOURS)),
    },
    INTENT_ADD_BATTERY: {
        vol.Optional(SLOT_BATTERY_TYPE, description="The battery type, such as CR2032 or AAA"): vol.All(
            cv.string, vol.Length(min=1, max=MAX_TYPE_LENGTH)
        ),
        vol.Optional(SLOT_COUNT, description=f"How many to buy, 1 to {MAX_EXTRA_ADD}. Default 1"): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=MAX_EXTRA_ADD)
        ),
    },
}

# Intent name: (title, what it does, for an AI agent choosing a tool).
INTENTS: dict[str, tuple[str, str]] = {
    INTENT_PROBLEMS: (
        "Devices with problems",
        "Lists the Zigbee, Matter and Wi-Fi devices Shepherd has flagged with an open problem, and the reason",
    ),
    INTENT_OFFLINE: ("Offline devices", "Lists the devices Shepherd sees as offline right now"),
    INTENT_BATTERIES_DUE: (
        "Batteries due",
        "Lists the devices that need a new battery in the next 30 days, the battery types to buy and the spares "
        "in stock",
    ),
    INTENT_DEVICE_STATUS: (
        "Device status",
        "Reports on one device tracked by Shepherd: online or offline, signal, recent drop-outs, battery and "
        "open problems",
    ),
    INTENT_NETWORK_SCORE: (
        "Network score",
        "Gives each network's Shepherd mesh score out of 100 and the main thing pulling it down",
    ),
    INTENT_BATTERY_REPLACED: (
        "Battery replaced",
        "Records in Shepherd that the user has just put a new battery in a device. Only call it when the user "
        "says they changed the battery",
    ),
    INTENT_INCIDENTS: (
        "Network incidents",
        "Lists Shepherd's recent incidents: several devices with problems at the same time, grouped, with the "
        "likely cause (a router that went offline, a power cut, the whole network) and whether they are back. "
        "For questions such as what went wrong on the network last night",
    ),
    INTENT_MAP_ADVICE: (
        "Network map advice",
        "Gives Shepherd's advice from the last routing scan: devices on a weak link and the router each should "
        "use instead, routers that are a single point of failure, and the rooms where an extra router would help "
        "most. Give a device name for the advice about that device only",
    ),
    INTENT_MUTE_DEVICE: (
        "Mute device",
        "Stops Shepherd flagging and alerting on one device's problems for a set number of hours; it ends by "
        "itself. This changes a setting. Before calling it, tell the user which device and for how long, and "
        "only call it after they have confirmed. Never guess the device or the time: if Shepherd answers that "
        "several devices match, ask the user which one",
    ),
    INTENT_ADD_BATTERY: (
        "Add battery to shopping list",
        "Adds a battery type and a count to Shepherd's battery to-do list in Home Assistant. This changes the "
        "list. Before calling it, tell the user the type and the count, and only call it after they have "
        "confirmed. Never guess the battery type",
    ),
}
# The intents that change something: every other one only reads.
CHANGE_INTENTS = (INTENT_BATTERY_REPLACED, INTENT_MUTE_DEVICE, INTENT_ADD_BATTERY)


async def _async_mute(hass: HomeAssistant, ieee: str, name: str, hours: Any, user_id: str | None) -> str:
    """Mute one device through the mute_device action, which checks the user and the values again."""
    if hours is None:
        return NO_MUTE_TIME
    try:
        await hass.services.async_call(
            DOMAIN,
            "mute_device",
            {"ieee": ieee, "duration": {"hours": hours}},
            blocking=True,
            context=Context(user_id=user_id),
        )
    except Unauthorized:
        return MUTE_ADMIN_ONLY
    except (HomeAssistantError, vol.Invalid) as err:
        return mute_failed_speech(name, err)
    return muted_speech(name, hours)


async def _async_add_battery(hass: HomeAssistant, tracker: Z2MTracker, slots: dict, user_id: str | None) -> str:
    battery_type = str(slots.get(SLOT_BATTERY_TYPE) or "").strip()
    if not battery_type:
        return NO_BATTERY_TYPE
    try:
        await async_require_admin(hass, user_id)
    except Unauthorized:
        return ADD_BATTERY_ADMIN_ONLY
    # The to-do list can be turned off in the options: then there is nowhere to show it.
    platforms = hass.data.get(f"{DOMAIN}_platforms")
    if platforms is not None and "todo" not in {str(platform) for platform in platforms}:
        return NO_BATTERY_LIST
    count = slots.get(SLOT_COUNT) or 1
    try:
        listed, total = await tracker.async_add_shopping_extra(battery_type, count)
    except ValueError as err:
        return str(err)
    return battery_added_speech(listed, count, total)


async def async_answer(
    hass: HomeAssistant, intent_type: str, device: str | None, user_id: str | None, slots: dict | None = None
) -> str:
    """The spoken answer to one intent. Never raises for something the user can be told. `slots`
    holds what the intent takes besides the device, already checked against SLOTS."""
    tracker: Z2MTracker | None = hass.data.get(DOMAIN)
    if tracker is None:
        return NOT_LOADED
    if not tracker.available:
        return APP_UNREACHABLE
    data = tracker.data
    slots = slots or {}
    if intent_type == INTENT_INCIDENTS:
        return incidents_speech(data, slots.get(SLOT_HOURS) or INCIDENT_HOURS)
    if intent_type == INTENT_MAP_ADVICE and not str(device or "").strip():
        return map_advice_speech(data)
    if intent_type == INTENT_ADD_BATTERY:
        return await _async_add_battery(hass, tracker, slots, user_id)
    if intent_type == INTENT_PROBLEMS:
        return problems_speech(data)
    if intent_type == INTENT_OFFLINE:
        return offline_speech(data)
    if intent_type == INTENT_BATTERIES_DUE:
        return batteries_speech(data, tracker.battery_alert_percent())
    if intent_type == INTENT_NETWORK_SCORE:
        return score_speech(data)
    match = match_device(data, device)
    if match.ieee is None:
        return no_match_speech(match)
    if intent_type == INTENT_DEVICE_STATUS:
        return device_speech(data, match.ieee)
    if intent_type == INTENT_MAP_ADVICE:
        return map_advice_speech(data, match.ieee)
    if intent_type == INTENT_MUTE_DEVICE:
        return await _async_mute(hass, match.ieee, match.name, slots.get(SLOT_HOURS), user_id)
    try:
        await async_require_admin(hass, user_id)
    except Unauthorized:
        return ADMIN_ONLY
    try:
        await tracker.async_battery_replaced(match.ieee)
    except TrackerAppError as err:
        return battery_replace_failed_speech(match.name, err)
    return battery_replaced_speech(match.name)


class ShepherdIntentHandler(intent.IntentHandler):
    """One Shepherd question or, for the three in CHANGE_INTENTS, action."""

    def __init__(self, intent_type: str) -> None:
        self.intent_type = intent_type
        self.title, self.description = INTENTS[intent_type]

    @property
    def slot_schema(self) -> dict | None:
        return SLOTS.get(self.intent_type)

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        slots = self.async_validate_slots(intent_obj.slots)
        values = {name: (slot or {}).get("value") for name, slot in slots.items()}
        device = values.pop(SLOT_DEVICE, None)
        response = intent_obj.create_response()
        if self.intent_type not in CHANGE_INTENTS:
            response.response_type = intent.IntentResponseType.QUERY_ANSWER
        response.async_set_speech(
            await async_answer(intent_obj.hass, self.intent_type, device, intent_obj.context.user_id, values)
        )
        return response


def _register_sentences(hass: HomeAssistant, intent_type: str, sentences: list[str]) -> Callable[[], None] | None:
    """Give the built-in agent these sentences for an intent, as a sentence trigger would. None
    when this Home Assistant has no way to (before 2025.10)."""
    # Imported here: conversation is optional, and its matcher isn't installed without it.
    from homeassistant.components.conversation.agent_manager import get_agent_manager

    def _said(result: Any, name: str) -> str | None:
        entity = (getattr(result, "entities", None) or {}).get(name)
        return str(getattr(entity, "value", None) or getattr(entity, "text", "") or "").strip() if entity else None

    async def _matched(user_input: Any, result: Any) -> str | None:
        device = _said(result, SLOT_DEVICE)
        slots: dict[str, Any] = {}
        if intent_type == INTENT_MUTE_DEVICE:
            # The sentence says "for a day" or "until tomorrow".
            slots[SLOT_HOURS] = MUTE_HOURS
        elif intent_type == INTENT_ADD_BATTERY:
            # One of the type: a sentence has no digits to give a count with.
            slots[SLOT_BATTERY_TYPE] = (_said(result, "battery") or "")[:MAX_TYPE_LENGTH]
        if device is None and intent_type == INTENT_DEVICE_STATUS:
            # "How is the hall door doing" lists the names, so the match carries no device.
            device = device_from_question(getattr(user_input, "text", ""))
        context = getattr(user_input, "context", None)
        return await async_answer(hass, intent_type, device, getattr(context, "user_id", None), slots)

    register = getattr(get_agent_manager(hass), "register_trigger", None)
    if register is None:
        return None
    try:
        # Home Assistant 2026.5 and later.
        return register(sentences=sentences, trigger_callback=_matched)
    except TypeError:
        # From 2025.10 until early 2026 the same two things went in one object.
        from homeassistant.components.conversation.trigger import TriggerDetails

        return register(TriggerDetails(sentences=sentences, callback=_matched))


class _DeviceStatusSentences:
    """The device status sentences name the devices, so they follow the tracker's list: the
    old ones are taken away and new ones given whenever a device joins, leaves or is renamed."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._sentences: list[str] = []
        self._unregister: Callable[[], None] | None = None
        self._stop_listening: Callable[[], None] | None = None

    @callback
    def async_start(self) -> bool:
        """False when this Home Assistant takes no sentences from integrations."""
        if not self._register(self._wanted()):
            return False
        tracker: Z2MTracker | None = self.hass.data.get(DOMAIN)
        if tracker is not None:
            self._stop_listening = tracker.async_add_listener(self._refresh)
        return True

    def _wanted(self) -> list[str]:
        # Before the app's first answer there are no devices, so only "Shepherd status of".
        tracker: Z2MTracker | None = self.hass.data.get(DOMAIN)
        return device_status_sentences(tracker.data if tracker is not None else {})

    def _register(self, sentences: list[str]) -> bool:
        unregister = _register_sentences(self.hass, INTENT_DEVICE_STATUS, sentences)
        if unregister is None:
            return False
        self._sentences, self._unregister = sentences, unregister
        return True

    @callback
    def _refresh(self) -> None:
        try:
            sentences = self._wanted()
            if sentences == self._sentences:
                return
            self._drop()
            self._register(sentences)
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Couldn't update the device names Assist knows", exc_info=True)

    def _drop(self) -> None:
        unregister, self._unregister, self._sentences = self._unregister, None, []
        if unregister is not None:
            unregister()

    @callback
    def async_stop(self) -> None:
        if self._stop_listening is not None:
            self._stop_listening()
            self._stop_listening = None
        self._drop()


@callback
def async_setup_assist(hass: HomeAssistant) -> Callable[[], None]:
    """Register the intents and the sentences. Returns what undoes it, for the entry's unload.
    Assist is optional: without it, or with a Home Assistant that does this differently, the
    rest of the integration still loads."""
    undo: list[Callable[[], None]] = []
    for intent_type in INTENTS:
        intent.async_register(hass, ShepherdIntentHandler(intent_type))
        undo.append(lambda intent_type=intent_type: intent.async_remove(hass, intent_type))
    if "conversation" in hass.config.components:
        try:
            for intent_type in INTENTS:
                if intent_type == INTENT_DEVICE_STATUS:
                    by_name = _DeviceStatusSentences(hass)
                    # Before the start, so a half-made registration is undone too.
                    undo.append(by_name.async_stop)
                    unregister = by_name.async_stop if by_name.async_start() else None
                else:
                    unregister = _register_sentences(hass, intent_type, list(SENTENCES[intent_type]))
                    if unregister is not None:
                        undo.append(unregister)
                if unregister is None:
                    _LOGGER.debug("This Home Assistant takes no sentences from integrations; AI agents still work")
                    break
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Couldn't give Assist the Shepherd sentences; AI agents still work", exc_info=True)

    @callback
    def _remove() -> None:
        for one in undo:
            try:
                one()
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Couldn't remove an Assist registration", exc_info=True)

    return _remove
