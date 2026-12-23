"""Reach the wallbox over Home Assistant's shared Modbus connections."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

from modbus_connection import (
    ClientClosedError,
    ModbusConnectionError,
    ModbusProtocolError,
    ModbusTcpParams,
    ModbusTimeoutError,
    ModbusUnit,
)

from homeassistant.components.modbus import async_get_temporary_unit, async_get_unit
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant, callback

from .const import CONF_UNIT_ID

REQUEST_TIMEOUT = 2.0
# RS-485 gateways need a short pause between two requests.
MESSAGE_SPACING = 0.05

# A lost or garbled frame. An exception response means the wallbox did answer.
_LOST_FRAME = (ModbusTimeoutError, ModbusConnectionError, ModbusProtocolError)


class Link:
    """Reads registers and writes single ones."""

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


def _params(data: Mapping[str, Any]) -> ModbusTcpParams:
    return ModbusTcpParams(host=data[CONF_HOST], port=data[CONF_PORT])


@callback
def async_get_link(hass: HomeAssistant, entry: ConfigEntry) -> Link:
    """Return the link for a config entry, held until the entry is unloaded."""
    data = entry.data
    return Link(async_get_unit(hass, entry, _params(data), data[CONF_UNIT_ID]))


@asynccontextmanager
async def async_get_temporary_link(
    hass: HomeAssistant, data: Mapping[str, Any]
) -> AsyncIterator[Link]:
    """Hold a link while the config flow checks the settings."""
    params = _params(data)
    async with async_get_temporary_unit(hass, params, data[CONF_UNIT_ID]) as unit:
        yield Link(unit)
