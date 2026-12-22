"""Registers of the Heidelberg Energy Control and what they mean."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

# Input registers
LAYOUT_ADDRESS: Final = 4
STATUS_ADDRESS: Final = 5
STATUS_COUNT: Final = 14
LIMITS_ADDRESS: Final = 100
LIMITS_COUNT: Final = 2

# Holding registers
CONTROL_ADDRESS: Final = 257
CONTROL_COUNT: Final = 6
# The only register that is ever written.
CURRENT_LIMIT_ADDRESS: Final = 261
# The wallbox only knows these steps (A), apart from 0.
CHARGE_CURRENTS: Final = (6, 10, 12, 16)

# The first register layout known to have the whole control block.
CONTROL_LAYOUT: Final = 0x108

CHARGING_STATES: Final = {
    2: "a1",
    3: "a2",
    4: "b1",
    5: "b2",
    6: "c1",
    7: "c2",
    8: "derating",
    9: "e",
    10: "f",
    11: "error",
}
ERROR_STATES: Final = {"e", "error"}
_CONNECTED: Final = {2: False, 3: False, 4: True, 5: True, 6: True, 7: True, 8: True}
_CHARGING_ALLOWED: Final = {7, 8}
# A phase carries current from here on; vehicles never charge with less than 6 A.
_PHASE_IN_USE: Final = 10

type Value = float | int | str | bool | None


@dataclass(frozen=True, slots=True)
class WallboxInfo:
    """What does not change while the wallbox is running."""

    layout: int
    min_current: int
    max_current: int

    @property
    def version(self) -> str:
        """Return the register layout version, one hex digit per part."""
        return f"{self.layout >> 8}.{self.layout >> 4 & 0xF}.{self.layout & 0xF}"

    @property
    def charge_currents(self) -> tuple[int, ...]:
        """Return the steps within the limits set inside the wallbox."""
        return tuple(
            current
            for current in CHARGE_CURRENTS
            if self.min_current <= current <= self.max_current
        )

    @property
    def has_control(self) -> bool:
        """Return whether the control registers can be read."""
        return self.layout >= CONTROL_LAYOUT


def decode_info(layout: int, limits: list[int]) -> WallboxInfo | None:
    """Return the fixed data, or None if this cannot be a wallbox."""
    maximum, minimum = limits
    if not (0x100 <= layout < 0x1000 and 6 <= minimum <= maximum <= 32):
        return None
    return WallboxInfo(layout, minimum, maximum)


def _signed(word: int) -> int:
    return word - 0x10000 if word & 0x8000 else word


def decode_status(words: list[int]) -> dict[str, Value]:
    """Decode input registers 5 to 18."""
    state, i1, i2, i3, temperature, u1, u2, u3, lock, power = words[:10]
    return {
        "charging_state": CHARGING_STATES.get(state),
        "vehicle_connected": _CONNECTED.get(state),
        "charging": state in _CHARGING_ALLOWED and power > 0,
        "active_phases": sum(current >= _PHASE_IN_USE for current in (i1, i2, i3)),
        "current_l1": i1 / 10,
        "current_l2": i2 / 10,
        "current_l3": i3 / 10,
        "temperature": _signed(temperature) / 10,
        "voltage_l1": u1,
        "voltage_l2": u2,
        "voltage_l3": u3,
        "external_lock": lock == 1,
        "power": power,
        "energy_since_power_on": (words[10] << 16 | words[11]) / 1000,
        "energy_total": (words[12] << 16 | words[13]) / 1000,
    }


def decode_control(words: list[int]) -> dict[str, Value]:
    """Decode holding registers 257 to 262; 260 is reserved."""
    watchdog, standby, lock, _, current, failsafe = words
    return {
        "watchdog_timeout": watchdog / 1000,
        "standby": standby == 0,
        "remote_lock": lock == 1,
        "current_limit": current / 10,
        "failsafe_current": failsafe / 10,
    }
