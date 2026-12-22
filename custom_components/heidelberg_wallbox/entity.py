"""Common base of all entities."""

from __future__ import annotations

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL
from .control import ChargeControl
from .coordinator import WallboxCoordinator


class WallboxEntity(CoordinatorEntity[WallboxCoordinator]):
    """One value of the wallbox."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: WallboxCoordinator, description: EntityDescription
    ) -> None:
        """Set up the entity. The wallbox has no serial number to go by."""
        super().__init__(coordinator)
        self.entity_description = description
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer=MANUFACTURER,
            model=MODEL,
            name=entry.title,
            sw_version=coordinator.info.version,
        )


class WallboxControlEntity(WallboxEntity):
    """Something the user chooses."""

    def __init__(
        self,
        coordinator: WallboxCoordinator,
        control: ChargeControl,
        description: EntityDescription,
    ) -> None:
        """Set up the entity."""
        super().__init__(coordinator, description)
        self.control = control

    @property
    def available(self) -> bool:
        """Stay usable while the wallbox is silent, stopping must be possible."""
        return True

    def check_taken(self, taken: bool) -> None:
        """Tell the user if the wallbox has not reacted yet."""
        if not taken:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="write_failed"
            )
