"""The amount of energy to charge."""

from __future__ import annotations

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntityDescription,
    NumberMode,
    RestoreNumber,
)
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import WallboxConfigEntry
from .entity import WallboxControlEntity

# Commands wait for each other in the control.
PARALLEL_UPDATES = 0

ENERGY_LIMIT = NumberEntityDescription(
    key="energy_limit",
    translation_key="energy_limit",
    device_class=NumberDeviceClass.ENERGY,
    native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
    native_min_value=0,
    native_max_value=200,
    native_step=0.5,
    mode=NumberMode.BOX,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WallboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the number if control is turned on in the options."""
    coordinator = entry.runtime_data
    if control := coordinator.control:
        async_add_entities([EnergyLimit(coordinator, control, ENERGY_LIMIT)])


class EnergyLimit(WallboxControlEntity, RestoreNumber):
    """Charging is switched off after this amount. 0 means no limit."""

    @property
    def native_value(self) -> float:
        """Return what was chosen."""
        return self.control.energy_limit

    async def async_added_to_hass(self) -> None:
        """Take over the limit from before the restart."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_number_data()) and last.native_value:
            self.control.energy_limit = last.native_value

    async def async_set_native_value(self, value: float) -> None:
        """Choose the limit. It counts from the next poll on."""
        self.control.energy_limit = value
        self.async_write_ha_state()
