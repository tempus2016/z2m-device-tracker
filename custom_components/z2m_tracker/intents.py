"""Ask Shepherd through Assist.

Two routes lead to the same answers (speech.py builds them):

- Intents, registered with Home Assistant's intent helper. AI conversation agents get them as
  tools: through llm.py from Home Assistant 2026.8, on their own before that.
- English sentences for the built-in agent, registered the way a sentence trigger registers its
  own, so nobody has to copy a custom_sentences file.

Only ShepherdBatteryReplaced changes anything, and like the battery_replaced action it is for
administrators (a voice satellite has no user and passes, as an automation does).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import intent

from .const import DOMAIN
from .services import async_require_admin
from .speech import (
    ADMIN_ONLY,
    APP_UNREACHABLE,
    INTENT_BATTERIES_DUE,
    INTENT_BATTERY_REPLACED,
    INTENT_DEVICE_STATUS,
    INTENT_NETWORK_SCORE,
    INTENT_OFFLINE,
    INTENT_PROBLEMS,
    NOT_LOADED,
    SENTENCES,
    batteries_speech,
    battery_replace_failed_speech,
    battery_replaced_speech,
    device_from_question,
    device_speech,
    device_status_sentences,
    match_device,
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
}
# The intents that take a device name.
DEVICE_INTENTS = (INTENT_DEVICE_STATUS, INTENT_BATTERY_REPLACED)


async def async_answer(hass: HomeAssistant, intent_type: str, device: str | None, user_id: str | None) -> str:
    """The spoken answer to one intent. Never raises for something the user can be told."""
    tracker: Z2MTracker | None = hass.data.get(DOMAIN)
    if tracker is None:
        return NOT_LOADED
    if not tracker.available:
        return APP_UNREACHABLE
    data = tracker.data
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
    """One Shepherd question or, for the battery change, action."""

    def __init__(self, intent_type: str) -> None:
        self.intent_type = intent_type
        self.title, self.description = INTENTS[intent_type]

    @property
    def slot_schema(self) -> dict | None:
        return DEVICE_SLOT if self.intent_type in DEVICE_INTENTS else None

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        slots = self.async_validate_slots(intent_obj.slots)
        device = (slots.get(SLOT_DEVICE) or {}).get("value")
        response = intent_obj.create_response()
        if self.intent_type != INTENT_BATTERY_REPLACED:
            response.response_type = intent.IntentResponseType.QUERY_ANSWER
        response.async_set_speech(
            await async_answer(intent_obj.hass, self.intent_type, device, intent_obj.context.user_id)
        )
        return response


def _register_sentences(hass: HomeAssistant, intent_type: str, sentences: list[str]) -> Callable[[], None] | None:
    """Give the built-in agent these sentences for an intent, as a sentence trigger would. None
    when this Home Assistant has no way to (before 2025.10)."""
    # Imported here: conversation is optional, and its matcher isn't installed without it.
    from homeassistant.components.conversation.agent_manager import get_agent_manager

    async def _matched(user_input: Any, result: Any) -> str | None:
        entity = (getattr(result, "entities", None) or {}).get(SLOT_DEVICE)
        device = str(getattr(entity, "value", None) or getattr(entity, "text", "") or "").strip() if entity else None
        if device is None and intent_type == INTENT_DEVICE_STATUS:
            # "How is the hall door doing" lists the names, so the match carries no device.
            device = device_from_question(getattr(user_input, "text", ""))
        context = getattr(user_input, "context", None)
        return await async_answer(hass, intent_type, device, getattr(context, "user_id", None))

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
