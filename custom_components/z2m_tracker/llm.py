"""Shepherd's Assist intents as tools for AI conversation agents.

Home Assistant 2026.8 and later ask each integration for its tools through this file. Earlier
versions never load it: there, every registered intent is already a tool.
"""

from __future__ import annotations

from homeassistant.components.llm import LLMTools
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import intent
from homeassistant.helpers.llm import LLM_API_ASSIST, IntentTool, LLMContext, Tool, ToolAnnotations

from .const import DOMAIN
from .intents import CHANGE_INTENTS, INTENTS

# Everything stays inside Shepherd. Three tools write (a battery change, a mute that ends by itself,
# a line on the battery list); none deletes anything, and each tells the agent to ask the user first.
_READ = ToolAnnotations(read_only=True, destructive=False, idempotent=True, open_world=False)
_RECORD = ToolAnnotations(read_only=False, destructive=False, idempotent=False, open_world=False)


@callback
def async_get_tools(hass: HomeAssistant, llm_context: LLMContext, api_id: str) -> LLMTools | None:
    """One tool per Shepherd intent, for the Assist API, while the integration is loaded."""
    if api_id != LLM_API_ASSIST or hass.data.get(DOMAIN) is None:
        return None
    tools: list[Tool] = [
        IntentTool(
            f"{DOMAIN}__{handler.intent_type}",
            handler,
            title=INTENTS[handler.intent_type][0],
            integration=DOMAIN,
            annotations=_RECORD if handler.intent_type in CHANGE_INTENTS else _READ,
        )
        for handler in intent.async_get(hass)
        if handler.intent_type in INTENTS
    ]
    return LLMTools(tools=tools) if tools else None
