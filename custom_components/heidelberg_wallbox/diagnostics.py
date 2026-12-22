"""Data to attach to a bug report."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .coordinator import WallboxConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: WallboxConfigEntry
) -> dict[str, Any]:
    """Return settings, connection and the last values."""
    coordinator = entry.runtime_data
    return {
        "data": async_redact_data(dict(entry.data), {CONF_HOST}),
        "options": dict(entry.options),
        "connection": coordinator.wallbox.link_type,
        "layout": coordinator.info.version,
        "last_update_success": coordinator.last_update_success,
        "failed_polls": coordinator.failed_polls,
        "values": coordinator.data,
        "control": coordinator.control.as_dict() if coordinator.control else None,
        "sessions": coordinator.tracker.as_dict(),
    }
