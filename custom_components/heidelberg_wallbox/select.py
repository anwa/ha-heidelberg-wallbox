"""The choice of the charging current."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .coordinator import WallboxConfigEntry
from .entity import WallboxControlEntity

# Commands wait for each other in the control.
PARALLEL_UPDATES = 0

CHARGE_CURRENT = SelectEntityDescription(
    key="charge_current", translation_key="charge_current"
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WallboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the choice if control is turned on in the options."""
    coordinator = entry.runtime_data
    if coordinator.control:
        async_add_entities(
            [ChargeCurrent(coordinator, coordinator.control, CHARGE_CURRENT)]
        )


class ChargeCurrent(WallboxControlEntity, SelectEntity, RestoreEntity):
    """The current per phase while charging. Kept while nothing charges."""

    @property
    def options(self) -> list[str]:
        """Return the steps within the limits set inside the wallbox."""
        return [str(current) for current in self.control.currents]

    @property
    def current_option(self) -> str:
        """Return what was chosen."""
        return str(self.control.current)

    async def async_added_to_hass(self) -> None:
        """Take over the current from before the restart."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state in self.options:
            self.control.current = int(last.state)

    async def async_select_option(self, option: str) -> None:
        """Choose the current."""
        self.check_taken(await self.control.async_set_current(int(option)))
