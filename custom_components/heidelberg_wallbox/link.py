"""Two ways to reach the wallbox.

Many RS-485 gateways mix up the answers when two TCP connections ask at the same
time. If the YAML configuration already has a Modbus hub for the gateway, its
connection is used instead of opening a second one.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any, Protocol

from modbus_connection import (
    ClientClosedError,
    ModbusConnectionError,
    ModbusProtocolError,
    ModbusTcpParams,
    ModbusTimeoutError,
    ModbusUnit,
)

from homeassistant.components.modbus import (
    async_get_temporary_unit,
    async_get_unit,
    get_hub,
)
from homeassistant.components.modbus.const import (
    CALL_TYPE_REGISTER_HOLDING,
    CALL_TYPE_REGISTER_INPUT,
    CALL_TYPE_WRITE_REGISTER,
    DATA_MODBUS_HUBS,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant, callback

from .const import CONF_UNIT_ID

REQUEST_TIMEOUT = 2.0
# RS-485 gateways need a short pause between two requests.
MESSAGE_SPACING = 0.05

# A lost or garbled frame. An exception response means the wallbox did answer.
_LOST_FRAME = (ModbusTimeoutError, ModbusConnectionError, ModbusProtocolError)


class HubError(Exception):
    """The YAML hub got no good answer; it has already logged the reason."""


class Link(Protocol):
    """Reads registers and writes single ones."""

    async def async_read_input(self, address: int, count: int) -> list[int]:
        """Read input registers."""

    async def async_read_holding(self, address: int, count: int) -> list[int]:
        """Read holding registers."""

    async def async_write(self, address: int, value: int) -> None:
        """Write one holding register."""


class SharedLink:
    """A unit on one of Home Assistant's shared connections."""

    def __init__(self, unit: ModbusUnit) -> None:
        """Wrap the unit; no I/O happens here."""
        self._unit = unit
        unit.require_timeout(REQUEST_TIMEOUT)
        unit.set_message_spacing(MESSAGE_SPACING)

    async def async_read_input(self, address: int, count: int) -> list[int]:
        """Read input registers."""
        return await self._async_ask(self._unit.read_input_registers, address, count)

    async def async_read_holding(self, address: int, count: int) -> list[int]:
        """Read holding registers."""
        return await self._async_ask(self._unit.read_holding_registers, address, count)

    async def async_write(self, address: int, value: int) -> None:
        """Write one holding register."""
        await self._async_ask(self._unit.write_register, address, value)

    async def _async_ask(self, call: Any, *args: int) -> Any:
        """Call, asking once more if the answer got lost."""
        try:
            return await call(*args)
        except ClientClosedError:
            raise
        except _LOST_FRAME:
            return await call(*args)


class YamlHubLink:
    """The connection of a Modbus hub from the YAML configuration.

    The hub queues all requests, so nothing overlaps on the RS-485 bus. It also
    repeats lost requests by itself.
    """

    def __init__(self, hass: HomeAssistant, name: str, unit_id: int) -> None:
        """Remember the hub by name, a reload of the YAML file replaces it."""
        self._hass = hass
        self._name = name
        self._unit_id = unit_id
        # Fails early if the hub is missing. Deprecated, ends with 2027.10.
        get_hub(hass, name)

    async def async_read_input(self, address: int, count: int) -> list[int]:
        """Read input registers."""
        return await self._async_read(CALL_TYPE_REGISTER_INPUT, address, count)

    async def async_read_holding(self, address: int, count: int) -> list[int]:
        """Read holding registers."""
        return await self._async_read(CALL_TYPE_REGISTER_HOLDING, address, count)

    async def async_write(self, address: int, value: int) -> None:
        """Write one holding register."""
        if await self._async_call(CALL_TYPE_WRITE_REGISTER, address, value) is None:
            raise HubError(f"Modbus hub {self._name} could not write {address}")

    async def _async_call(self, call: str, address: int, value: int) -> Any:
        hub = self._hass.data.get(DATA_MODBUS_HUBS, {}).get(self._name)
        if hub is None or not hub.connected:
            raise HubError(f"Modbus hub {self._name} is not connected")
        return await hub.async_pb_call(self._unit_id, address, value, call)

    async def _async_read(self, call: str, address: int, count: int) -> list[int]:
        result = await self._async_call(call, address, count)
        if result is None or len(result.registers) != count:
            raise HubError(f"Modbus hub {self._name} could not read {address}")
        return list(result.registers)


@callback
def async_find_yaml_hub(hass: HomeAssistant, data: Mapping[str, Any]) -> str | None:
    """Return the name of the YAML hub that is connected to the same gateway."""
    endpoint = ("tcp", data[CONF_HOST].lower(), data[CONF_PORT])
    for name, hub in hass.data.get(DATA_MODBUS_HUBS, {}).items():
        if hub.endpoint == endpoint:
            return name
    return None


def _params(data: Mapping[str, Any]) -> ModbusTcpParams:
    return ModbusTcpParams(host=data[CONF_HOST], port=data[CONF_PORT])


@callback
def async_get_link(hass: HomeAssistant, entry: ConfigEntry) -> Link:
    """Return the link for a config entry, held until the entry is unloaded."""
    unit_id = entry.data[CONF_UNIT_ID]
    if name := async_find_yaml_hub(hass, entry.data):
        return YamlHubLink(hass, name, unit_id)
    return SharedLink(async_get_unit(hass, entry, _params(entry.data), unit_id))


@asynccontextmanager
async def async_get_temporary_link(
    hass: HomeAssistant, data: Mapping[str, Any]
) -> AsyncIterator[Link]:
    """Hold a link while the config flow checks the settings."""
    unit_id = data[CONF_UNIT_ID]
    if name := async_find_yaml_hub(hass, data):
        yield YamlHubLink(hass, name, unit_id)
        return
    async with async_get_temporary_unit(hass, _params(data), unit_id) as unit:
        yield SharedLink(unit)
