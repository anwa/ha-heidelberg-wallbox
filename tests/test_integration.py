"""The integration in a real Home Assistant core, talking Modbus TCP."""

import asyncio
import json
from pathlib import Path

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntryState,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

DOMAIN = "heidelberg_wallbox"
SENSOR = "sensor"
BINARY = "binary_sensor"


def _input(gateway, unit=1, **extra):
    return {"host": "127.0.0.1", "port": gateway.port, "unit_id": unit, **extra}


async def _submit(hass, user_input):
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert flow["type"] == "form", flow
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], user_input)
    await hass.async_block_till_done()
    return result


async def _add(hass, gateway, unit=1, name="Garage"):
    result = await _submit(hass, _input(gateway, unit, name=name))
    assert result["type"] == "create_entry", result
    return result["result"]


def _state(hass, entry, key, platform=SENSOR):
    entity_id = er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"{entry.entry_id}_{key}"
    )
    assert entity_id, key
    return hass.states.get(entity_id)


async def _refresh(hass, entry):
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def _yaml_hub(hass, gateway):
    """Set up a Modbus hub the way a YAML configuration does."""
    sensor = {
        "name": "YAML state",
        "slave": 1,
        "address": 5,
        "input_type": "input",
        "data_type": "uint16",
        "scan_interval": 1,
    }
    hub = {
        "name": "hub1",
        "type": "tcp",
        "host": "127.0.0.1",
        "port": gateway.port,
        "timeout": 1,
        "sensors": [sensor],
    }
    assert await async_setup_component(hass, "modbus", {"modbus": [hub]})
    await hass.async_block_till_done()
    for _ in range(50):
        if (state := hass.states.get("sensor.yaml_state")) and state.state == "2":
            return
        await asyncio.sleep(0.05)
    raise AssertionError("the YAML hub does not read")


async def test_add_a_wallbox(hass, gateway) -> None:
    """Device, values and units arrive."""
    entry = await _add(hass, gateway)
    assert entry.state is ConfigEntryState.LOADED

    [device] = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert (device.name, device.sw_version) == ("Garage", "1.0.8")

    assert _state(hass, entry, "charging_state").state == "a1"
    values = {}
    for key in (
        "power",
        "energy_total",
        "voltage_l1",
        "temperature",
        "current_limit",
        "failsafe_current",
        "watchdog_timeout",
        "max_current",
    ):
        state = _state(hass, entry, key)
        unit = state.attributes["unit_of_measurement"]
        values[key] = (float(state.state), unit)
    assert values == {
        "power": (0, "VA"),
        "energy_total": (4266.992, "kWh"),
        "voltage_l1": (231, "V"),
        "temperature": (15.2, "°C"),
        "current_limit": (0, "A"),
        "failsafe_current": (0, "A"),
        "watchdog_timeout": (60, "s"),
        "max_current": (16, "A"),
    }
    binary = {
        key: _state(hass, entry, key, BINARY).state
        for key in ("vehicle_connected", "charging", "external_lock", "remote_lock")
    }
    assert binary == {
        "vehicle_connected": "off",
        "charging": "off",
        "external_lock": "on",
        "remote_lock": "on",
    }


async def test_a_vehicle_charges(hass, gateway) -> None:
    """Changes show up with the next poll."""
    entry = await _add(hass, gateway)
    gateway.set(5, "0007 003c 003c 003c")
    gateway.set(14, "1022")
    gateway.set(261, "003c", function=3)
    await _refresh(hass, entry)
    assert _state(hass, entry, "charging_state").state == "c2"
    assert _state(hass, entry, "charging", BINARY).state == "on"
    assert float(_state(hass, entry, "power").state) == 4130
    assert float(_state(hass, entry, "current_limit").state) == 6


def _counter(gateway, watt_hours):
    """Set the total energy."""
    gateway.set(17, f"{watt_hours >> 16:04x} {watt_hours & 0xFFFF:04x}")


async def test_session_and_events(hass, gateway) -> None:
    """A session is followed over a reload and ends with unplugging."""
    entry = await _add(hass, gateway)
    seen = []
    event_id = _state(hass, entry, "session", "event").entity_id

    def remember(event):
        state = event.data["new_state"]
        if event.data["entity_id"] == event_id and state and state.state != "unknown":
            kind = state.attributes["event_type"]
            if kind and (not seen or seen[-1][0] != state.state):
                seen.append((state.state, kind, state.attributes.get("reason")))

    hass.bus.async_listen("state_changed", remember)
    _counter(gateway, 100000)
    gateway.set(5, "0004")
    await _refresh(hass, entry)
    gateway.set(5, "0007 003c 003c 0000")
    gateway.set(14, "0ac8")
    await _refresh(hass, entry)
    _counter(gateway, 103500)
    await _refresh(hass, entry)
    assert float(_state(hass, entry, "session_energy").state) == 3.5
    assert _state(hass, entry, "active_phases").state == "2"
    assert float(_state(hass, entry, "session_peak_power").state) == 2760
    started = _state(hass, entry, "session_start").state
    assert dt_util.parse_datetime(started)

    # The counter goes on while the entry is not loaded.
    await hass.config_entries.async_unload(entry.entry_id)
    _counter(gateway, 105000)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert float(_state(hass, entry, "session_energy").state) == 5
    assert _state(hass, entry, "session_start").state == started

    gateway.set(5, "0005 0000 0000 0000")
    gateway.set(14, "0000")
    await _refresh(hass, entry)
    gateway.set(5, "0002")
    await _refresh(hass, entry)
    assert float(_state(hass, entry, "session_energy").state) == 0
    assert _state(hass, entry, "session_start").state == "unknown"
    assert float(_state(hass, entry, "last_session_energy").state) == 5
    assert _state(hass, entry, "last_session_start").state == started
    assert dt_util.parse_datetime(_state(hass, entry, "last_session_end").state)
    assert [event[1:] for event in seen] == [
        ("connected", None),
        ("charging_started", None),
        ("charging_stopped", "vehicle"),
        ("disconnected", None),
    ]


async def test_failed_polls_do_not_repeat_events(hass, gateway) -> None:
    """An event is reported once, even if the next polls fail."""
    entry = await _add(hass, gateway)
    gateway.set(5, "0004")
    await _refresh(hass, entry)
    first = _state(hass, entry, "session", "event")
    assert first.attributes["event_type"] == "connected"
    gateway.silent = True
    await _refresh(hass, entry)
    assert entry.runtime_data.events == []
    assert _state(hass, entry, "session", "event").state == first.state


async def test_a_running_session_is_saved_and_removed(hass, gateway, tmp_path) -> None:
    """The file is written while charging goes on, and goes with the entry."""
    gateway.set(5, "0004")
    entry = await _add(hass, gateway)
    file = tmp_path / ".storage" / f"{DOMAIN}.{entry.entry_id}"
    for _ in range(30):
        # Polling faster than the delay must not put off saving.
        await _refresh(hass, entry)
        await asyncio.sleep(0.05)
    assert json.loads(file.read_text("utf-8"))["data"]["current"]
    await hass.config_entries.async_remove(entry.entry_id)
    assert not file.exists()


async def test_diagnostics(hass, gateway) -> None:
    """The report can be written as JSON and does not name the host."""
    from custom_components.heidelberg_wallbox.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = await _add(hass, gateway)
    report = await async_get_config_entry_diagnostics(hass, entry)
    assert "127.0.0.1" not in json.dumps(report, default=str)
    assert (report["connection"], report["layout"]) == ("SharedLink", "1.0.8")


async def test_only_reads(hass, gateway) -> None:
    """Without control turned on, no register is ever written."""
    entry = await _add(hass, gateway)
    await _refresh(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert gateway.functions == {3, 4}


async def test_shares_the_connection_of_the_yaml_hub(hass, gateway) -> None:
    """Next to a YAML hub no second connection is opened, both keep reading."""
    await _yaml_hub(hass, gateway)
    assert gateway.connections == 1
    entry = await _add(hass, gateway)
    assert _state(hass, entry, "charging_state").state == "a1"

    gateway.set(5, "0004")
    for _ in range(5):
        await _refresh(hass, entry)
    assert _state(hass, entry, "charging_state").state == "b1"
    await asyncio.sleep(1.2)
    assert hass.states.get("sensor.yaml_state").state == "4"
    assert gateway.connections == 1
    assert gateway.functions == {3, 4}

    # Removing the entry leaves the hub alone.
    await hass.config_entries.async_remove(entry.entry_id)
    gateway.set(5, "0005")
    await asyncio.sleep(1.2)
    assert hass.states.get("sensor.yaml_state").state == "5"
    assert gateway.connections == 1


async def test_yaml_hub_errors(hass, gateway) -> None:
    """The form names the mistake when it checks through the YAML hub."""
    await _yaml_hub(hass, gateway)
    gateway.add_wallbox(7, layout="0000")
    result = await _submit(hass, _input(gateway, 7, name="x"))
    assert result["errors"] == {"base": "not_a_wallbox"}
    gateway.wallboxes[8] = {3: {}, 4: {}}
    result = await _submit(hass, _input(gateway, 8, name="x"))
    assert result["errors"] == {"base": "cannot_connect"}


async def test_yaml_hub_removed_and_reloaded(hass, gateway) -> None:
    """Without the hub the entry opens a connection of its own after a reload."""
    from homeassistant.components.modbus.const import DATA_MODBUS_HUBS

    await _yaml_hub(hass, gateway)
    entry = await _add(hass, gateway)
    hub = hass.data[DATA_MODBUS_HUBS].pop("hub1")
    await hub.async_close()
    for _ in range(3):
        await _refresh(hass, entry)
    assert _state(hass, entry, "power").state == "unavailable"

    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert _state(hass, entry, "power").state == "0"
    assert gateway.connections == 2


async def test_older_layout(hass, gateway) -> None:
    """Without control registers their entities do not exist."""
    gateway.add_wallbox(2, layout="0107")
    del gateway.wallboxes[2][3]
    entry = await _add(hass, gateway, 2)
    registry = er.async_get(hass)
    keys = {
        entity.unique_id.removeprefix(f"{entry.entry_id}_")
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    assert "charging_state" in keys
    assert not keys & {"current_limit", "failsafe_current", "remote_lock", "standby"}


async def test_a_lost_answer_is_asked_again(hass, gateway) -> None:
    """One lost frame is not even noticed."""
    entry = await _add(hass, gateway)
    gateway.set(14, "0001")
    gateway.lose = 1
    await _refresh(hass, entry)
    assert float(_state(hass, entry, "power").state) == 1


async def test_outage_and_recovery(hass, gateway) -> None:
    """Two failed polls keep the values, the third shows the outage."""
    entry = await _add(hass, gateway)
    gateway.silent = True
    seen = []
    for _ in range(3):
        await _refresh(hass, entry)
        seen.append(_state(hass, entry, "voltage_l1").state)
    assert seen == ["231", "231", "unavailable"]
    gateway.silent = False
    await _refresh(hass, entry)
    assert _state(hass, entry, "voltage_l1").state == "231"


async def test_flow_errors(hass, gateway) -> None:
    """Every mistake is named, and the same wallbox is not added twice."""
    result = await _submit(hass, _input(gateway, 99, name="x"))
    assert result["errors"] == {"base": "cannot_connect"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], _input(gateway, name="x")
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    result = await _submit(hass, _input(gateway, name="y"))
    assert (result["type"], result["reason"]) == ("abort", "already_configured")


async def test_reconfigure_and_options(hass, gateway) -> None:
    """The entities survive a new Modbus address."""
    entry = await _add(hass, gateway)
    gateway.add_wallbox(5)
    entity_id = _state(hass, entry, "power").entity_id
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], _input(gateway, 5)
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.state is ConfigEntryState.LOADED
    assert _state(hass, entry, "power").entity_id == entity_id

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        flow["flow_id"], {"scan_interval": 30}
    )
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval.total_seconds() == 30


def test_translations_are_complete() -> None:
    """German and English have the same keys, and every entity has a name."""
    folder = Path(__file__).parents[1] / "custom_components" / DOMAIN / "translations"

    def keys(node, prefix=""):
        if not isinstance(node, dict):
            assert node
            return {prefix}
        return {k for name, sub in node.items() for k in keys(sub, f"{prefix}.{name}")}

    de, en = (
        json.loads((folder / f"{lang}.json").read_text("utf-8"))
        for lang in ("de", "en")
    )
    assert keys(de) == keys(en)

    from custom_components.heidelberg_wallbox import (
        binary_sensor,
        event,
        number,
        select,
        sensor,
        switch,
    )
    from custom_components.heidelberg_wallbox.control import STATUSES
    from custom_components.heidelberg_wallbox.registers import CHARGING_STATES

    groups = {
        SENSOR: (
            *sensor.SENSORS,
            *sensor.CONTROL_SENSORS,
            *sensor.LIMIT_SENSORS,
            sensor.STATUS_SENSOR,
            sensor.ENERGY_LEFT_SENSOR,
        ),
        "switch": (switch.CHARGE_SWITCH, switch.LIMIT_SWITCH),
        "number": (number.ENERGY_LIMIT,),
        "select": (select.CHARGE_CURRENT,),
        BINARY: binary_sensor.BINARY_SENSORS + binary_sensor.CONTROL_BINARY_SENSORS,
    }
    for platform, descriptions in groups.items():
        named = {d.translation_key for d in descriptions if d.translation_key}
        assert named == set(en["entity"][platform])
    status = en["entity"][SENSOR]["control_status"]["state"]
    assert set(status) == set(STATUSES)
    [name] = en["entity"]["event"]
    assert name == event.SESSION_EVENT.translation_key
    attributes = en["entity"]["event"][name]["state_attributes"]
    assert set(attributes["event_type"]["state"]) == set(event.EVENTS)
    states = en["entity"][SENSOR]["charging_state"]["state"]
    assert set(states) == set(CHARGING_STATES.values())
