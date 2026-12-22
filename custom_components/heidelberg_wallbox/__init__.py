"""Heidelberg Energy Control wallboxes over Modbus TCP."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady

from .const import DOMAIN
from .coordinator import WallboxConfigEntry, WallboxCoordinator, session_store
from .link import async_get_link
from .wallbox import READ_ERRORS, NotAWallboxError, Wallbox

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.EVENT,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: WallboxConfigEntry) -> bool:
    """Set up one wallbox."""
    wallbox = Wallbox(async_get_link(hass, entry))
    try:
        info = await wallbox.async_identify()
    except READ_ERRORS as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"error": str(err)},
        ) from err
    except NotAWallboxError as err:
        raise ConfigEntryError(
            translation_domain=DOMAIN, translation_key="not_a_wallbox"
        ) from err

    coordinator = WallboxCoordinator(hass, entry, wallbox, info)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    if coordinator.control:
        coordinator.control.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WallboxConfigEntry) -> bool:
    """Unload a wallbox."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        if control := entry.runtime_data.control:
            await control.async_close()
        await entry.runtime_data.async_save()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: WallboxConfigEntry) -> None:
    """Delete the stored sessions together with the wallbox."""
    await session_store(hass, entry).async_remove()
