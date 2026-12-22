"""Sensors of the wallbox."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    EntityCategory,
    UnitOfApparentPower,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .control import STATUSES
from .coordinator import WallboxConfigEntry
from .entity import WallboxControlEntity, WallboxEntity
from .registers import CHARGING_STATES

# The coordinator does all the reading.
PARALLEL_UPDATES = 0


def _current(key: str) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    )


def _voltage(key: str) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
    )


def _energy(key: str, *, enabled: bool) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
        entity_registry_enabled_default=enabled,
    )


def _time(key: str) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key, translation_key=key, device_class=SensorDeviceClass.TIMESTAMP
    )


def _charging_time(key: str) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
    )


def _peak_power(key: str) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.APPARENT_POWER,
        native_unit_of_measurement=UnitOfApparentPower.VOLT_AMPERE,
        suggested_display_precision=0,
    )


def _setting(
    key: str,
    unit: str = UnitOfElectricCurrent.AMPERE,
    device_class: SensorDeviceClass = SensorDeviceClass.CURRENT,
) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=device_class,
        native_unit_of_measurement=unit,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
    )


SENSORS: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="charging_state",
        translation_key="charging_state",
        device_class=SensorDeviceClass.ENUM,
        options=list(CHARGING_STATES.values()),
    ),
    SensorEntityDescription(
        key="power",
        device_class=SensorDeviceClass.APPARENT_POWER,
        native_unit_of_measurement=UnitOfApparentPower.VOLT_AMPERE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
    ),
    _energy("energy_total", enabled=True),
    _energy("energy_since_power_on", enabled=False),
    SensorEntityDescription(
        key="active_phases",
        translation_key="active_phases",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    _energy("session_energy", enabled=True),
    _time("session_start"),
    _charging_time("session_charging_time"),
    _peak_power("session_peak_power"),
    # Not a counter, the next session may well be smaller.
    SensorEntityDescription(
        key="last_session_energy",
        translation_key="last_session_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
    ),
    _time("last_session_start"),
    _time("last_session_end"),
    _charging_time("last_session_charging_time"),
    _peak_power("last_session_peak_power"),
    _current("current_l1"),
    _current("current_l2"),
    _current("current_l3"),
    _voltage("voltage_l1"),
    _voltage("voltage_l2"),
    _voltage("voltage_l3"),
    SensorEntityDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=1,
    ),
)

# Only there if the wallbox has the control registers.
CONTROL_SENSORS: tuple[SensorEntityDescription, ...] = (
    _current("current_limit"),
    _setting("failsafe_current"),
    _setting("watchdog_timeout", UnitOfTime.SECONDS, SensorDeviceClass.DURATION),
)

# Only there if control is turned on in the options.
STATUS_SENSOR = SensorEntityDescription(
    key="control_status",
    translation_key="control_status",
    device_class=SensorDeviceClass.ENUM,
    options=STATUSES,
)

ENERGY_LEFT_SENSOR = SensorEntityDescription(
    key="energy_left",
    translation_key="energy_left",
    device_class=SensorDeviceClass.ENERGY,
    native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
    suggested_display_precision=2,
)

# Set by switches inside the wallbox, read once at the start.
LIMIT_SENSORS: tuple[SensorEntityDescription, ...] = (
    _setting("min_current"),
    _setting("max_current"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WallboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    coordinator = entry.runtime_data
    control = CONTROL_SENSORS if coordinator.info.has_control else ()
    async_add_entities(
        [
            *(WallboxSensor(coordinator, sensor) for sensor in (*SENSORS, *control)),
            *(WallboxLimitSensor(coordinator, sensor) for sensor in LIMIT_SENSORS),
        ]
    )
    if control := coordinator.control:
        async_add_entities(
            [
                WallboxStatusSensor(coordinator, control, STATUS_SENSOR),
                WallboxEnergyLeftSensor(coordinator, control, ENERGY_LEFT_SENSOR),
            ]
        )


class WallboxSensor(WallboxEntity, SensorEntity):
    """A value that is polled."""

    @property
    def native_value(self) -> float | int | str | datetime | None:
        """Return the last value read."""
        return self.coordinator.data.get(self.entity_description.key)


class WallboxLimitSensor(WallboxEntity, SensorEntity):
    """A limit set inside the wallbox."""

    @property
    def native_value(self) -> int:
        """Return the limit."""
        return getattr(self.coordinator.info, self.entity_description.key)


class WallboxStatusSensor(WallboxControlEntity, SensorEntity):
    """Why the vehicle is charging or not."""

    @property
    def native_value(self) -> str:
        """Return the reason that counts most."""
        return self.control.status


class WallboxEnergyLeftSensor(WallboxControlEntity, SensorEntity):
    """How much is still charged. Unknown while there is no limit."""

    @property
    def native_value(self) -> float | None:
        """Return the rest of the amount."""
        return self.control.energy_left
