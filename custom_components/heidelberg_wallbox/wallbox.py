"""Read one Heidelberg Energy Control."""

from __future__ import annotations

from modbus_connection import ModbusError

from .link import HubReadError, Link
from .registers import (
    CONTROL_ADDRESS,
    CONTROL_COUNT,
    LAYOUT_ADDRESS,
    LIMITS_ADDRESS,
    LIMITS_COUNT,
    STATUS_ADDRESS,
    STATUS_COUNT,
    Value,
    WallboxInfo,
    decode_control,
    decode_info,
    decode_status,
)

READ_ERRORS = (ModbusError, OSError, HubReadError)


class NotAWallboxError(Exception):
    """The device answered, but not like a Heidelberg Energy Control."""


class Wallbox:
    """A Heidelberg Energy Control. Only ever reads, never writes."""

    def __init__(self, link: Link) -> None:
        """Wrap the link; no I/O happens here."""
        self._link = link

    @property
    def link_type(self) -> str:
        """Return which way the wallbox is reached, for diagnostics."""
        return type(self._link).__name__

    async def async_identify(self) -> WallboxInfo:
        """Read the register layout and the limits set inside the wallbox."""
        [layout] = await self._link.async_read_input(LAYOUT_ADDRESS, 1)
        limits = await self._link.async_read_input(LIMITS_ADDRESS, LIMITS_COUNT)
        if (info := decode_info(layout, limits)) is None:
            raise NotAWallboxError
        return info

    async def async_read(self, info: WallboxInfo) -> dict[str, Value]:
        """Read all values."""
        values = decode_status(
            await self._link.async_read_input(STATUS_ADDRESS, STATUS_COUNT)
        )
        if info.has_control:
            values |= decode_control(
                await self._link.async_read_holding(CONTROL_ADDRESS, CONTROL_COUNT)
            )
        return values
