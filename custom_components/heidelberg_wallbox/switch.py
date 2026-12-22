"""The switches for charging and for the energy limit."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import WallboxConfigEntry
from .entity import WallboxControlEntity

# Commands wait for each other in the control.
PARALLEL_UPDATES = 0

CHARGE_SWITCH = SwitchEntityDescription(key="charge", translation_key="charge")
LIMIT_SWITCH = SwitchEntityDescription(
    key="limit_energy", translation_key="limit_energy"
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WallboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switches if control is turned on in the options."""
    coordinator = entry.runtime_data
    if control := coordinator.control:
        async_add_entities(
            [
                WallboxSwitch(coordinator, control, CHARGE_SWITCH),
                EnergyLimitSwitch(coordinator, control, LIMIT_SWITCH),
            ]
        )


class WallboxSwitch(WallboxControlEntity, SwitchEntity):
    """On means: charge as soon as it is released and a vehicle asks for it."""

    @property
    def is_on(self) -> bool:
        """Return what was chosen, not whether current flows."""
        return self.control.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Allow charging."""
        self.check_taken(await self.control.async_switch(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Set 0 A."""
        self.check_taken(await self.control.async_switch(False))


class EnergyLimitSwitch(WallboxControlEntity, SwitchEntity):
    """On until the amount is charged or the vehicle is unplugged."""

    @property
    def is_on(self) -> bool:
        """Return whether the limit holds."""
        return self.control.energy_limited

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Limit the energy from now on."""
        self.control.async_limit_energy(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Charge without a limit."""
        self.control.async_limit_energy(False)
