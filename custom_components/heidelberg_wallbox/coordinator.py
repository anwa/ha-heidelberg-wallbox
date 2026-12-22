"""Poll one wallbox."""

from __future__ import annotations

from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import DEFAULT_SCAN_INTERVAL, DOMAIN, MAX_FAILED_POLLS
from .registers import WallboxInfo
from .session import Event, SessionTracker
from .wallbox import READ_ERRORS, Wallbox

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# Every event is saved at once, a running session at least this often (seconds).
SAVE_INTERVAL = 300

type WallboxConfigEntry = ConfigEntry[WallboxCoordinator]


def session_store(hass: HomeAssistant, entry: ConfigEntry) -> Store[dict[str, Any]]:
    """Return where the sessions of a wallbox are kept."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")


class WallboxCoordinator(DataUpdateCoordinator[dict[str, Any]]):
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
        self.failed_polls = 0
        self.events: list[Event] = []
        self.tracker = SessionTracker()
        self._store = session_store(hass, entry)
        self._next_save = 0.0

    async def _async_setup(self) -> None:
        """Load the sessions."""
        self.tracker = SessionTracker(await self._store.async_load())

    async def async_save(self) -> None:
        """Write the sessions now, before the entry is unloaded."""
        await self._store.async_save(self.tracker.as_dict())

    async def _async_update_data(self) -> dict[str, Any]:
        """Read all values and follow the session."""
        self.events = []
        try:
            values = await self.wallbox.async_read(self.info)
        except READ_ERRORS as err:
            self.failed_polls += 1
            if not self.data or self.failed_polls >= MAX_FAILED_POLLS:
                raise UpdateFailed(f"Wallbox does not answer: {err}") from err
            _LOGGER.debug("Failed poll %d: %s", self.failed_polls, err)
            return self.data
        self.failed_polls = 0
        self.events = self.tracker.update(dt_util.utcnow(), values)
        now = time.monotonic()
        if self.events or (self.tracker.current and now >= self._next_save):
            self._store.async_delay_save(self.tracker.as_dict, 1)
            self._next_save = now + SAVE_INTERVAL
        return values | self.tracker.values()
