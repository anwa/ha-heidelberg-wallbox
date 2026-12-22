"""Control: current may only flow while everything agrees to it."""

import asyncio
from datetime import timedelta

import pytest
from test_integration import _add, _counter, _refresh, _state, _yaml_hub

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir

RELEASE = "input_boolean.release"
CURRENTS = (6, 10, 12, 16)
WAITING = "0006"
CHARGING = "0007 003c 003c 003c"


@pytest.fixture(autouse=True)
def fast_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """Do not wait five seconds for a repeated command."""
    monkeypatch.setattr(
        "custom_components.heidelberg_wallbox.control.CHECK_INTERVAL",
        timedelta(seconds=0.1),
    )


async def _options(hass, entry, **options):
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"scan_interval": 10, **options}
    )
    await hass.async_block_till_done()
    return result


async def _controlled(hass, gateway, release=None, **options):
    """Add a wallbox with control and a vehicle that wants to charge."""
    if release is not None:
        hass.states.async_set(RELEASE, release)
        options["release_entity"] = RELEASE
    gateway.set(5, WAITING)
    entry = await _add(hass, gateway)
    await _options(hass, entry, control=True, **options)
    return entry


async def _call(hass, entry, platform, service, key, **data):
    entity_id = _state(hass, entry, key, platform).entity_id
    await hass.services.async_call(
        platform, service, {"entity_id": entity_id, **data}, blocking=True
    )
    await hass.async_block_till_done()


async def _switch(hass, entry, on):
    await _call(hass, entry, "switch", f"turn_{'on' if on else 'off'}", "charge")


async def _current(hass, entry, value):
    await _call(
        hass, entry, "select", "select_option", "charge_current", option=str(value)
    )


async def _number(hass, entry, key, value):
    await _call(hass, entry, "number", "set_value", key, value=value)


def _limit(gateway):
    return gateway.wallboxes[1][3][261]


def _status(hass, entry):
    return _state(hass, entry, "control_status").state


async def _until(condition, seconds=3):
    for _ in range(int(seconds / 0.05)):
        if condition():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("did not happen in time")


async def test_start_change_and_stop(hass, gateway) -> None:
    """The chosen current arrives at once, and only in register 261."""
    entry = await _controlled(hass, gateway)
    assert _status(hass, entry) == "stopped"
    await _current(hass, entry, 10)
    assert gateway.writes == []
    await _switch(hass, entry, True)
    assert _limit(gateway) == 100
    assert float(_state(hass, entry, "current_limit").state) == 10
    assert _status(hass, entry) == "waiting"
    await _current(hass, entry, 12)
    assert _limit(gateway) == 120
    gateway.set(5, CHARGING)
    gateway.set(14, "1022")
    await _refresh(hass, entry)
    assert _status(hass, entry) == "charging"
    await _switch(hass, entry, False)
    assert _limit(gateway) == 0
    assert _state(hass, entry, "charge", "switch").state == "off"
    # Nothing is written twice.
    await _refresh(hass, entry)
    assert gateway.writes == [(261, 100), (261, 120), (261, 0)]


async def test_no_control_entities_by_default(hass, gateway) -> None:
    """Control has to be turned on."""
    entry = await _add(hass, gateway)
    assert entry.runtime_data.control is None
    assert not hass.states.async_entity_ids("switch")
    assert not hass.states.async_entity_ids("number")
    assert not hass.states.async_entity_ids("select")


async def test_only_the_steps_of_the_wallbox(hass, gateway) -> None:
    """Only 6, 10, 12 and 16 A exist, and not above the limit inside."""
    gateway.set(100, "000d 0006")
    entry = await _controlled(hass, gateway)
    options = _state(hass, entry, "charge_current", "select").attributes["options"]
    assert options == ["6", "10", "12"]
    await _switch(hass, entry, True)
    for current in (16, 8, 0):
        with pytest.raises(HomeAssistantError):
            await _current(hass, entry, current)
    # Even a wrong value inside never reaches the wallbox.
    await entry.runtime_data.control.async_set_current(16)
    assert gateway.writes == [(261, 60), (261, 0)]


async def test_no_step_fits(hass, gateway) -> None:
    """Then there is no charging, but no crash either."""
    gateway.set(100, "0008 0007")
    entry = await _controlled(hass, gateway)
    await _switch(hass, entry, True)
    assert gateway.writes == []


@pytest.mark.parametrize("state", ["off", "unknown", "unavailable", "", "1"])
async def test_everything_but_on_is_no_release(hass, gateway, state) -> None:
    """Current stops with the state change, without waiting for a poll."""
    entry = await _controlled(hass, gateway, release="on")
    await _switch(hass, entry, True)
    assert _limit(gateway) == 60
    hass.states.async_set(RELEASE, state)
    await _until(lambda: _limit(gateway) == 0, 1)
    await _until(lambda: _status(hass, entry) == "not_released")
    hass.states.async_set(RELEASE, "on")
    await _until(lambda: _limit(gateway) == 60, 1)


async def test_missing_release_entity(hass, gateway) -> None:
    """A deleted release entity is no release."""
    entry = await _controlled(hass, gateway, release="on")
    await _switch(hass, entry, True)
    hass.states.async_remove(RELEASE)
    await _until(lambda: _limit(gateway) == 0, 1)


async def test_switch_does_not_get_around_the_release(hass, gateway) -> None:
    """Neither the switch nor the current lets anything flow."""
    entry = await _controlled(hass, gateway, release="off")
    await _switch(hass, entry, True)
    await _current(hass, entry, 16)
    await _refresh(hass, entry)
    assert gateway.writes == []
    assert _status(hass, entry) == "not_released"


async def test_release_expires(hass, gateway) -> None:
    """A release that is no longer confirmed ends without a state change."""
    entry = await _controlled(hass, gateway, release="on", release_timeout=1)
    await _switch(hass, entry, True)
    for _ in range(6):
        # The same state again counts as a confirmation.
        await asyncio.sleep(0.25)
        hass.states.async_set(RELEASE, "on")
        assert _limit(gateway) == 60
    await _until(lambda: _limit(gateway) == 0)
    await _until(lambda: _status(hass, entry) == "release_expired")
    hass.states.async_set(RELEASE, "on")
    await _until(lambda: _limit(gateway) == 60, 1)


async def test_lost_stop_command_is_repeated(hass, gateway) -> None:
    """Stopping is reported as failed and comes through later by itself."""
    entry = await _controlled(hass, gateway)
    await _switch(hass, entry, True)
    gateway.lose_writes = True
    with pytest.raises(HomeAssistantError):
        await _switch(hass, entry, False)
    assert _limit(gateway) == 60
    assert _status(hass, entry) == "write_failed"
    gateway.lose_writes = False
    await _until(lambda: _limit(gateway) == 0)
    await hass.async_block_till_done()
    await _until(lambda: _status(hass, entry) == "stopped")


async def test_wallbox_that_ignores_the_command(hass, gateway) -> None:
    """Reading back finds out that an acknowledged command had no effect."""
    entry = await _controlled(hass, gateway)
    gateway.ignore_writes = True
    with pytest.raises(HomeAssistantError):
        await _switch(hass, entry, True)
    assert _status(hass, entry) == "write_failed"
    gateway.ignore_writes = False
    await _until(lambda: _limit(gateway) == 60)


async def test_stopping_during_an_outage(hass, gateway) -> None:
    """The switch works while the wallbox is silent; it stops on return."""
    entry = await _controlled(hass, gateway)
    await _switch(hass, entry, True)
    gateway.silent = True
    for _ in range(3):
        await _refresh(hass, entry)
    assert _state(hass, entry, "power").state == "unavailable"
    with pytest.raises(HomeAssistantError):
        await _switch(hass, entry, False)
    assert _state(hass, entry, "charge", "switch").state == "off"
    gateway.silent = False
    await _until(lambda: _limit(gateway) == 0)


async def test_release_lost_during_an_outage(hass, gateway) -> None:
    """The current is taken away as soon as the wallbox answers again."""
    entry = await _controlled(hass, gateway, release="on")
    await _switch(hass, entry, True)
    gateway.silent = True
    hass.states.async_set(RELEASE, "off")
    await asyncio.sleep(0.5)
    assert _limit(gateway) == 60
    gateway.silent = False
    await _until(lambda: _limit(gateway) == 0)


async def test_foreign_change_is_corrected(hass, gateway) -> None:
    """A limit from somewhere else lasts until the next poll."""
    entry = await _controlled(hass, gateway)
    gateway.set(261, "00a0", function=3)
    await _refresh(hass, entry)
    assert _limit(gateway) == 0


async def test_restart_stops_and_remembers_the_current(hass, gateway) -> None:
    """After a reload charging is off, the chosen current is still there."""
    entry = await _controlled(hass, gateway)
    await _current(hass, entry, 12)
    await _number(hass, entry, "energy_limit", 20)
    await _switch(hass, entry, True)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert _limit(gateway) == 0
    # Somebody else left a current behind in the meantime.
    gateway.set(261, "0064", function=3)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _limit(gateway) == 0
    assert _state(hass, entry, "charge", "switch").state == "off"
    assert float(_state(hass, entry, "charge_current", "select").state) == 12
    assert float(_state(hass, entry, "energy_limit", "number").state) == 20


async def test_stopping_home_assistant(hass, gateway) -> None:
    """0 A is set before the connection goes, and nothing turns it on again."""
    entry = await _controlled(hass, gateway, release="on")
    await _switch(hass, entry, True)
    control = entry.runtime_data.control
    await hass.async_stop(force=True)
    assert _limit(gateway) == 0
    control.enabled = True
    assert control.target == 0


async def test_turning_control_off(hass, gateway) -> None:
    """Back to reading only: 0 A once, then hands off."""
    entry = await _controlled(hass, gateway)
    await _switch(hass, entry, True)
    await _options(hass, entry, control=False)
    assert _limit(gateway) == 0
    gateway.set(261, "0064", function=3)
    await _refresh(hass, entry)
    assert _limit(gateway) == 100


async def _limit_energy(hass, entry, on):
    await _call(hass, entry, "switch", f"turn_{'on' if on else 'off'}", "limit_energy")


async def _charge(hass, entry, gateway, watt_hours):
    _counter(gateway, watt_hours)
    await _refresh(hass, entry)


def _limited(hass, entry):
    """Return the switch and the rest."""
    return (
        _state(hass, entry, "limit_energy", "switch").state,
        _state(hass, entry, "energy_left").state,
    )


async def test_energy_limit(hass, gateway) -> None:
    """Charging ends after the amount, and the limit switches itself off."""
    entry = await _controlled(hass, gateway)
    await _charge(hass, entry, gateway, 100000)
    await _number(hass, entry, "energy_limit", 5)
    await _limit_energy(hass, entry, True)
    await _switch(hass, entry, True)
    await _charge(hass, entry, gateway, 104900)
    assert _limit(gateway) == 60
    assert _limited(hass, entry) == ("on", "0.1")
    await _charge(hass, entry, gateway, 105000)
    assert _limit(gateway) == 0
    assert _state(hass, entry, "charge", "switch").state == "off"
    assert _status(hass, entry) == "energy_limit"
    assert _limited(hass, entry) == ("off", "unknown")
    assert float(_state(hass, entry, "energy_limit", "number").state) == 5
    # The next start, e.g. by an automation, is not limited.
    await _switch(hass, entry, True)
    await _charge(hass, entry, gateway, 120000)
    assert _limit(gateway) == 60


async def test_without_the_switch_there_is_no_energy_limit(hass, gateway) -> None:
    """The amount alone does nothing."""
    entry = await _controlled(hass, gateway)
    await _charge(hass, entry, gateway, 100000)
    await _number(hass, entry, "energy_limit", 1)
    await _switch(hass, entry, True)
    await _charge(hass, entry, gateway, 130000)
    assert _limit(gateway) == 60
    # Switched on while charging, it counts from then on.
    await _limit_energy(hass, entry, True)
    await _charge(hass, entry, gateway, 130900)
    assert _limit(gateway) == 60
    await _limit_energy(hass, entry, False)
    await _charge(hass, entry, gateway, 140000)
    assert _limit(gateway) == 60


async def test_energy_limit_goes_on_after_a_pause(hass, gateway) -> None:
    """Stopping and starting does not give more than the amount."""
    entry = await _controlled(hass, gateway)
    await _charge(hass, entry, gateway, 100000)
    await _number(hass, entry, "energy_limit", 5)
    await _limit_energy(hass, entry, True)
    await _switch(hass, entry, True)
    await _charge(hass, entry, gateway, 103000)
    await _switch(hass, entry, False)
    await _switch(hass, entry, True)
    assert _limited(hass, entry) == ("on", "2.0")
    # A smaller amount than already charged ends it with the next poll.
    await _number(hass, entry, "energy_limit", 2)
    await _refresh(hass, entry)
    assert _limit(gateway) == 0


async def test_energy_limit_ends_with_unplugging(hass, gateway) -> None:
    """It can be chosen before plugging in, and holds for one vehicle."""
    entry = await _controlled(hass, gateway)
    gateway.set(5, "0002")
    await _charge(hass, entry, gateway, 100000)
    await _limit_energy(hass, entry, True)
    await _refresh(hass, entry)
    gateway.set(5, WAITING)
    await _refresh(hass, entry)
    # An error says nothing about the vehicle.
    gateway.set(5, "0009")
    await _refresh(hass, entry)
    assert _limited(hass, entry) == ("on", "10.0")
    gateway.set(5, "0002")
    await _refresh(hass, entry)
    assert _limited(hass, entry) == ("off", "unknown")


async def test_energy_limit_after_a_restart(hass, gateway) -> None:
    """The amount is kept, the switch is off."""
    entry = await _controlled(hass, gateway)
    await _number(hass, entry, "energy_limit", 7.5)
    await _limit_energy(hass, entry, True)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _limited(hass, entry) == ("off", "unknown")
    assert float(_state(hass, entry, "energy_limit", "number").state) == 7.5


@pytest.mark.parametrize(
    ("status", "registers"),
    [
        ("vehicle_idle", (5, "0005", 4)),
        ("error", (5, "0009", 4)),
        ("locked", (13, "0000", 4)),
        ("locked", (259, "0000", 3)),
    ],
)
async def test_status(hass, gateway, status, registers) -> None:
    """The status names what is in the way."""
    entry = await _controlled(hass, gateway)
    await _switch(hass, entry, True)
    address, value, function = registers
    gateway.set(address, value, function=function)
    await _refresh(hass, entry)
    assert _status(hass, entry) == status


@pytest.mark.parametrize(("address", "value"), [(262, "003c"), (257, "0000")])
async def test_unsafe_settings_are_reported(hass, gateway, address, value) -> None:
    """A wallbox that goes on without Home Assistant is a repair issue."""
    entry = await _controlled(hass, gateway)
    issues = ir.async_get(hass)
    issue = ("heidelberg_wallbox", f"failsafe_{entry.entry_id}")
    assert not issues.async_get_issue(*issue)
    gateway.set(address, value, function=3)
    await _refresh(hass, entry)
    assert issues.async_get_issue(*issue)
    gateway.set(257, "ea60", function=3)
    gateway.set(262, "0000", function=3)
    await _refresh(hass, entry)
    assert not issues.async_get_issue(*issue)


async def test_long_interval_is_shortened(hass, gateway) -> None:
    """Reading keeps the watchdog of the wallbox quiet."""
    entry = await _add(hass, gateway)
    await _options(hass, entry, scan_interval=300, control=True)
    assert entry.runtime_data.update_interval == timedelta(seconds=30)


async def test_old_wallbox_cannot_be_controlled(hass, gateway) -> None:
    """The form says so."""
    gateway.add_wallbox(2, layout="0107")
    entry = await _add(hass, gateway, 2)
    result = await _options(hass, entry, control=True)
    assert result["errors"] == {"control": "no_control"}


async def test_control_through_the_yaml_hub(hass, gateway) -> None:
    """Commands take the connection of the hub, a lost one is noticed."""
    await _yaml_hub(hass, gateway)
    entry = await _controlled(hass, gateway, release="on")
    await _switch(hass, entry, True)
    assert _limit(gateway) == 60
    gateway.lose_writes = True
    hass.states.async_set(RELEASE, "off")
    await _until(lambda: _status(hass, entry) == "write_failed", 8)
    gateway.lose_writes = False
    await _until(lambda: _limit(gateway) == 0, 8)
    assert gateway.connections == 1


async def test_commands_and_polls_at_the_same_time(hass, gateway) -> None:
    """The last command wins, and the shown limit is the real one."""
    entry = await _controlled(hass, gateway)
    coordinator = entry.runtime_data
    control = coordinator.control
    for step in range(10):
        await asyncio.gather(
            coordinator.async_refresh(),
            control.async_switch(True),
            control.async_set_current(CURRENTS[step % 4]),
            coordinator.async_refresh(),
            control.async_switch(step % 2 == 0),
        )
        wanted = CURRENTS[step % 4] * 10 if step % 2 == 0 else 0
        assert _limit(gateway) == wanted
        assert coordinator.data["current_limit"] == wanted / 10


async def test_events_are_not_repeated_by_commands(hass, gateway) -> None:
    """Switching writes states, but not the event of the last poll."""
    entry = await _controlled(hass, gateway)
    gateway.set(5, "0002")
    await _refresh(hass, entry)
    event = _state(hass, entry, "session", "event")
    assert event.attributes["event_type"] == "disconnected"
    await _switch(hass, entry, True)
    assert _state(hass, entry, "session", "event").state == event.state


async def test_diagnostics_with_control(hass, gateway) -> None:
    """The report tells what is wanted and why."""
    from custom_components.heidelberg_wallbox.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = await _controlled(hass, gateway, release="off")
    report = await async_get_config_entry_diagnostics(hass, entry)
    assert report["control"]["status"] == "stopped"
    assert report["control"]["target"] == 0
