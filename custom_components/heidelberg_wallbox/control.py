"""Decide which current the wallbox may use, and make sure that it does.

There is one rule: the wallbox gets the chosen current if charging is switched
on and released, and 0 A in every other case. Nothing but the current limit is
ever written.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import STATE_ON
from homeassistant.core import Event, HassJob, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .const import CONF_RELEASE_ENTITY, CONF_RELEASE_TIMEOUT, DOMAIN
from .registers import ERROR_STATES
from .wallbox import READ_ERRORS

if TYPE_CHECKING:
    from .coordinator import WallboxCoordinator

_LOGGER = logging.getLogger(__name__)

# How often a release is checked for its age and a failed command is repeated.
CHECK_INTERVAL: Final = timedelta(seconds=5)
# Commands in a row before giving up until the next check.
MAX_ATTEMPTS: Final = 3
DEFAULT_ENERGY_LIMIT: Final = 10

STATUS_CHARGING: Final = "charging"
STATUS_WAITING: Final = "waiting"
STATUS_VEHICLE_IDLE: Final = "vehicle_idle"
STATUS_NO_VEHICLE: Final = "no_vehicle"
STATUS_STOPPED: Final = "stopped"
STATUS_ENERGY_LIMIT: Final = "energy_limit"
STATUS_NOT_RELEASED: Final = "not_released"
STATUS_RELEASE_EXPIRED: Final = "release_expired"
STATUS_LOCKED: Final = "locked"
STATUS_ERROR: Final = "error"
STATUS_WRITE_FAILED: Final = "write_failed"
STATUSES: Final = [
    STATUS_CHARGING,
    STATUS_WAITING,
    STATUS_VEHICLE_IDLE,
    STATUS_NO_VEHICLE,
    STATUS_STOPPED,
    STATUS_ENERGY_LIMIT,
    STATUS_NOT_RELEASED,
    STATUS_RELEASE_EXPIRED,
    STATUS_LOCKED,
    STATUS_ERROR,
    STATUS_WRITE_FAILED,
]


class ChargeControl:
    """Everything that may let current flow, in one place."""

    def __init__(self, hass: HomeAssistant, coordinator: WallboxCoordinator) -> None:
        """Start switched off; charging never resumes by itself."""
        self._hass = hass
        self._coordinator = coordinator
        options = coordinator.config_entry.options
        self._release_entity: str | None = options.get(CONF_RELEASE_ENTITY)
        self._release_timeout: int = options.get(CONF_RELEASE_TIMEOUT, 0)
        self._issue_id = f"failsafe_{coordinator.config_entry.entry_id}"

        # Held while talking to the wallbox, so that a poll never brings back
        # a limit that has been changed in the meantime.
        self.lock = asyncio.Lock()
        self.enabled = False
        self.currents = coordinator.info.charge_currents
        # Without a step that fits, there is nothing but 0 A.
        self.current = self.currents[0] if self.currents else 0
        # kWh, counted from the moment the limit is switched on. It holds for one
        # vehicle and one start of Home Assistant, only the amount is kept.
        self.energy_limit: float = DEFAULT_ENERGY_LIMIT
        self.energy_limited = False
        self.write_failed = False
        self._limit_reached = False
        self._energy_start: float = 0
        self._energy_total: float = 0
        self._was_connected = False
        self._closed = False
        # Tenths of an ampere as last read; None if a command got lost.
        self._actual: int | None = None

    @callback
    def async_start(self) -> None:
        """Watch the release and the end of Home Assistant."""
        entry = self._coordinator.config_entry
        entry.async_on_unload(
            async_track_time_interval(self._hass, self._async_check, CHECK_INTERVAL)
        )
        entry.async_on_unload(
            self._hass.async_add_shutdown_job(HassJob(self.async_close))
        )
        if self._release_entity:
            entry.async_on_unload(
                async_track_state_change_event(
                    self._hass, self._release_entity, self._async_release_changed
                )
            )

    async def async_close(self) -> None:
        """Set 0 A for good, before unloading and when Home Assistant stops."""
        self._closed = True
        self.enabled = False
        async with self.lock:
            await self.async_apply()
        ir.async_delete_issue(self._hass, DOMAIN, self._issue_id)

    # What is wanted

    @property
    def release_problem(self) -> str | None:
        """Return why charging is not released, or None if it is."""
        if not self._release_entity:
            return None
        state = self._hass.states.get(self._release_entity)
        if state is None or state.state != STATE_ON:
            return STATUS_NOT_RELEASED
        if self._release_timeout:
            age = (dt_util.utcnow() - state.last_reported).total_seconds()
            if age > self._release_timeout:
                return STATUS_RELEASE_EXPIRED
        return None

    @property
    def target(self) -> int:
        """Return the limit the wallbox must have, in tenths of an ampere."""
        if self._closed or not self.enabled or self.release_problem:
            return 0
        return self.current * 10 if self.current in self.currents else 0

    @property
    def limit(self) -> float | None:
        """Return the limit the wallbox has, or None after a lost command."""
        return None if self._actual is None else self._actual / 10

    async def async_switch(self, on: bool) -> bool:
        """Switch charging on or off; return whether the wallbox has taken it."""
        self.enabled = on
        self._limit_reached = False
        return await self.async_update()

    async def async_set_current(self, current: int) -> bool:
        """Choose the current; return whether the wallbox has taken it."""
        self.current = current
        return await self.async_update()

    @callback
    def async_limit_energy(self, on: bool) -> None:
        """Start counting for the energy limit, or lift it."""
        self.energy_limited = on
        self._energy_start = self._energy_total
        self.async_show()

    @property
    def energy_left(self) -> float | None:
        """Return the kWh until charging ends, or None without a limit."""
        if not self.energy_limited:
            return None
        used = self._energy_total - self._energy_start
        return max(0, round(self.energy_limit - used, 3))

    @callback
    def take_poll(self, values: Mapping[str, Any]) -> None:
        """Compare with what the wallbox says, before anything is sent."""
        self._actual = round(values["current_limit"] * 10)
        self._energy_total = values["energy_total"]
        if self.energy_left == 0:
            self.energy_limited = False
            self._limit_reached = self.enabled
            self.enabled = False
        # None means that the wallbox does not know, e.g. during an error.
        if values["vehicle_connected"]:
            self._was_connected = True
        elif values["vehicle_connected"] is False and self._was_connected:
            # Unplugged. A limit chosen before plugging in is not affected.
            self._was_connected = False
            self.energy_limited = False
            self._limit_reached = False
        self._check_failsafe(values)

    # Getting it to the wallbox

    async def async_update(self) -> bool:
        """Send what is wanted now and show it."""
        async with self.lock:
            done = await self.async_apply()
            if self.limit is not None:
                self._coordinator.data["current_limit"] = self.limit
        self.async_show()
        return done

    @callback
    def async_show(self) -> None:
        """Write the states of all entities."""
        # The events of the last poll have been reported already.
        self._coordinator.events = []
        self._coordinator.async_update_listeners()

    async def async_apply(self) -> bool:
        """Write until the wallbox reads back what is wanted. Needs the lock."""
        error: Exception | None = None
        for _ in range(MAX_ATTEMPTS):
            # Asked anew each time, it may change while the wallbox answers.
            if self._actual == (target := self.target):
                break
            try:
                self._actual = await self._coordinator.wallbox.async_set_limit(target)
            except READ_ERRORS as err:
                self._actual = None
                error = err
                break
        failed = self._actual != self.target
        if failed and not self.write_failed:
            _LOGGER.warning(
                "%s has not taken the limit of %s A (%s), trying again",
                self._coordinator.config_entry.title,
                self.target / 10,
                error or f"it says {self.limit} A",
            )
        elif self.write_failed and not failed:
            _LOGGER.warning(
                "%s has taken the limit of %s A now",
                self._coordinator.config_entry.title,
                self.target / 10,
            )
        self.write_failed = failed
        return not failed

    async def _async_check(self, _now: datetime) -> None:
        """Notice an expired release, and repeat what has failed."""
        if not self._closed and not self.lock.locked() and self._actual != self.target:
            await self.async_update()

    async def _async_release_changed(self, _event: Event[Any]) -> None:
        if not self._closed:
            await self.async_update()

    # What to tell the user

    @property
    def status(self) -> str:
        """Return what charging is waiting for."""
        values = self._coordinator.data
        state = values["charging_state"]
        if self.write_failed:
            return STATUS_WRITE_FAILED
        if state in ERROR_STATES:
            return STATUS_ERROR
        if not self.enabled:
            return STATUS_ENERGY_LIMIT if self._limit_reached else STATUS_STOPPED
        if problem := self.release_problem:
            return problem
        # Both are True while unlocked.
        if not (values["external_lock"] and values["remote_lock"]):
            return STATUS_LOCKED
        if values["vehicle_connected"] is False:
            return STATUS_NO_VEHICLE
        if values["charging"]:
            return STATUS_CHARGING
        return STATUS_VEHICLE_IDLE if state == "b2" else STATUS_WAITING

    @callback
    def _check_failsafe(self, values: Mapping[str, Any]) -> None:
        """Warn if the wallbox would go on charging without Home Assistant."""
        interval = self._coordinator.update_interval
        assert interval
        watchdog = values["watchdog_timeout"]
        if values["failsafe_current"] == 0 and watchdog >= 2 * interval.total_seconds():
            ir.async_delete_issue(self._hass, DOMAIN, self._issue_id)
            return
        ir.async_create_issue(
            self._hass,
            DOMAIN,
            self._issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="failsafe",
            translation_placeholders={
                "name": self._coordinator.config_entry.title,
                "failsafe": f"{values['failsafe_current']:g}",
                "watchdog": f"{watchdog:g}",
                "interval": f"{interval.total_seconds():g}",
            },
        )

    def as_dict(self) -> dict[str, Any]:
        """Return the state for diagnostics."""
        return {
            "enabled": self.enabled,
            "current": self.current,
            "energy_limit": self.energy_limit,
            "energy_left": self.energy_left,
            "target": self.target / 10,
            "status": self.status,
            "release_entity": self._release_entity,
            "release_timeout": self._release_timeout,
        }
