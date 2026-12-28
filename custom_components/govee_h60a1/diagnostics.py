"""Download diagnostics."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import GoveeConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: GoveeConfigEntry) -> dict[str, Any]:
    """The state of the lamp, without anything that identifies it."""
    return {
        "configured": async_redact_data(dict(entry.data), set(entry.data)),
        "lamp": entry.runtime_data.diagnostics(),
    }
