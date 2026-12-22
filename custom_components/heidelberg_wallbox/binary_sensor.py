"""Binary sensors of the wallbox."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import WallboxConfigEntry
from .entity import WallboxEntity

# The coordinator does all the reading.
PARALLEL_UPDATES = 0

BINARY_SENSORS: tuple[BinarySensorEntityDescription, ...] = (
    BinarySensorEntityDescription(
        key="vehicle_connected",
        translation_key="vehicle_connected",
        device_class=BinarySensorDeviceClass.PLUG,
    ),
    BinarySensorEntityDescription(
        key="charging", device_class=BinarySensorDeviceClass.BATTERY_CHARGING
    ),
    # Home Assistant shows "on" as unlocked for this device class.
    BinarySensorEntityDescription(
        key="external_lock",
        translation_key="external_lock",
        device_class=BinarySensorDeviceClass.LOCK,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)

# Only there if the wallbox has the control registers.
CONTROL_BINARY_SENSORS: tuple[BinarySensorEntityDescription, ...] = (
    BinarySensorEntityDescription(
        key="remote_lock",
        translation_key="remote_lock",
        device_class=BinarySensorDeviceClass.LOCK,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BinarySensorEntityDescription(
        key="standby",
        translation_key="standby",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WallboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the binary sensors."""
    coordinator = entry.runtime_data
    control = CONTROL_BINARY_SENSORS if coordinator.info.has_control else ()
    async_add_entities(
        WallboxBinarySensor(coordinator, description)
        for description in (*BINARY_SENSORS, *control)
    )


class WallboxBinarySensor(WallboxEntity, BinarySensorEntity):
    """A yes or no from the wallbox."""

    @property
    def is_on(self) -> bool | None:
        """Return the last value read."""
        return self.coordinator.data.get(self.entity_description.key)
