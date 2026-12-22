"""Decoding, without Home Assistant around it."""

from conftest import CONTROL, IDLE, words
import pytest

from custom_components.heidelberg_wallbox.registers import (
    decode_control,
    decode_info,
    decode_status,
)

# Three phases with 16 A, made up.
CHARGING = "0007 00a0 009f 00a1 00fa 00e6 00e7 00e5 0001 2b20 0000 04d2 0041 1ff0"


def test_idle() -> None:
    """Values of a real wallbox."""
    values = decode_status(words(IDLE))
    assert values["charging_state"] == "a1"
    assert (values["vehicle_connected"], values["charging"]) == (False, False)
    assert values["temperature"] == 15.2
    assert values["active_phases"] == 0
    assert [values[f"voltage_l{phase}"] for phase in (1, 2, 3)] == [231, 233, 228]
    assert values["external_lock"] is True
    assert values["energy_total"] == 4266.992
    assert values["energy_since_power_on"] == 156.564


def test_charging() -> None:
    """A vehicle takes power."""
    values = decode_status(words(CHARGING))
    assert values["charging_state"] == "c2"
    assert (values["vehicle_connected"], values["charging"]) == (True, True)
    assert [values[f"current_l{phase}"] for phase in (1, 2, 3)] == [16, 15.9, 16.1]
    assert values["power"] == 11040
    assert values["active_phases"] == 3


@pytest.mark.parametrize(
    ("state", "name", "connected"),
    [(6, "c1", True), (9, "e", None), (10, "f", None), (1, None, None)],
)
def test_states_that_say_nothing_about_the_vehicle(state, name, connected) -> None:
    """Errors and unknown states do not pretend that nothing is connected."""
    values = decode_status([state, *words(CHARGING)[1:]])
    assert values["charging_state"] == name
    assert values["vehicle_connected"] is connected
    assert values["charging"] is False


def test_frost() -> None:
    """The temperature is signed."""
    status = words(IDLE)
    status[4] = 0xFFCE
    assert decode_status(status)["temperature"] == -5


def test_control() -> None:
    """Watchdog 60 s, standby disabled, not locked, no current."""
    assert decode_control(words(CONTROL)) == {
        "watchdog_timeout": 60,
        "standby": False,
        "remote_lock": True,
        "current_limit": 0,
        "failsafe_current": 0,
    }


def test_info() -> None:
    """The layout version decides about the control registers."""
    info = decode_info(0x108, [16, 6])
    assert info
    assert (info.version, info.min_current, info.max_current) == ("1.0.8", 6, 16)
    assert info.has_control
    older = decode_info(0x107, [16, 6])
    assert older
    assert not older.has_control


@pytest.mark.parametrize(
    ("layout", "limits"), [(0, [0, 0]), (0x108, [0, 0]), (0x108, [6, 16]), (5, [16, 6])]
)
def test_other_devices(layout, limits) -> None:
    """Something else at this address is not taken for a wallbox."""
    assert decode_info(layout, limits) is None
