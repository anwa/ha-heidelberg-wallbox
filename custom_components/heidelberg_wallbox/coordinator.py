"""Poll one wallbox."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DEFAULT_SCAN_INTERVAL, DOMAIN, MAX_FAILED_POLLS
from .registers import Value, WallboxInfo
from .wallbox import READ_ERRORS, Wallbox

_LOGGER = logging.getLogger(__name__)

type WallboxConfigEntry = ConfigEntry[WallboxCoordinator]


class WallboxCoordinator(DataUpdateCoordinator[dict[str, Value]]):
    """Read the wallbox, riding out a few failed polls on the last values."""

    config_entry: WallboxConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: WallboxConfigEntry,
        wallbox: Wallbox,
        info: WallboxInfo,
    ) -> None:
        """Set up the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.wallbox = wallbox
        self.info = info
        self._failed_polls = 0

    async def _async_update_data(self) -> dict[str, Value]:
        """Read all values."""
        try:
            values = await self.wallbox.async_read(self.info)
        except READ_ERRORS as err:
            self._failed_polls += 1
            if not self.data or self._failed_polls >= MAX_FAILED_POLLS:
                raise UpdateFailed(f"Wallbox does not answer: {err}") from err
            _LOGGER.debug("Failed poll %d: %s", self._failed_polls, err)
            return self.data
        self._failed_polls = 0
        return values
