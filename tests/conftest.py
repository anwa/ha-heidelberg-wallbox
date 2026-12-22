"""A real Home Assistant core against a fake Modbus TCP gateway.

The helper package pytest-homeassistant-custom-component lags behind the Home
Assistant release this integration needs, so the core is set up here.
"""

import asyncio
from pathlib import Path
import struct
import sys

import pytest

from homeassistant import bootstrap, config_entries, loader
from homeassistant.core import HomeAssistant

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))


def words(hex_words: str) -> list[int]:
    """Parse registers written as hexadecimal words."""
    return [int(word, 16) for word in hex_words.split()]


# Read from a real wallbox while no vehicle was connected.
IDLE = "0002 0000 0000 0000 0098 00e7 00e9 00e4 0001 0000 0002 6394 0041 1bf0"
CONTROL = "ea60 0004 0001 0000 0000 0000"


class FakeGateway:
    """A Modbus TCP gateway with wallboxes behind it."""

    def __init__(self) -> None:
        """Start with one wallbox at address 1."""
        self.wallboxes: dict[int, dict[int, dict[int, int]]] = {}
        self.requests: list[tuple[int, int, int]] = []
        self.functions: set[int] = set()
        self.connections = 0
        # Written registers, and what goes wrong with writing.
        self.writes: list[tuple[int, int]] = []
        self.lose_writes = False
        self.ignore_writes = False
        self.lose = 0
        self.silent = False
        self.port = 0
        self._server: asyncio.Server | None = None
        self._writers: set[asyncio.StreamWriter] = set()
        self.add_wallbox(1)

    def add_wallbox(self, unit: int, layout: str = "0108") -> None:
        """Add a wallbox; function 3 reads holding, function 4 input registers."""
        self.wallboxes[unit] = {3: {}, 4: {}}
        self.set(4, layout, unit)
        self.set(5, IDLE, unit)
        self.set(100, "0010 0006", unit)
        self.set(257, CONTROL, unit, function=3)

    def set(
        self, address: int, hex_words: str, unit: int = 1, function: int = 4
    ) -> None:
        """Change registers of a wallbox."""
        for offset, word in enumerate(words(hex_words)):
            self.wallboxes[unit][function][address + offset] = word

    async def start(self) -> None:
        """Listen on a free port."""
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", self.port)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        """Drop all links."""
        assert self._server
        self._server.close()
        for writer in list(self._writers):
            writer.close()
        await asyncio.sleep(0)

    async def _serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self.connections += 1
        self._writers.add(writer)
        try:
            while True:
                header = await reader.readexactly(7)
                transaction, _, length, unit = struct.unpack(">HHHB", header)
                pdu = await reader.readexactly(length - 1)
                function, address, count = struct.unpack(">BHH", pdu[:5])
                self.requests.append((unit, address, count))
                self.functions.add(function)
                if self.silent or unit not in self.wallboxes:
                    continue
                if self.lose:
                    self.lose -= 1
                    continue
                if function == 6:
                    if self.lose_writes:
                        continue
                    self.writes.append((address, count))
                    if not self.ignore_writes:
                        self.wallboxes[unit][3][address] = count
                    writer.write(header + pdu)
                    await writer.drain()
                    continue
                registers = self.wallboxes[unit].get(function, {})
                asked = range(address, address + count)
                if any(a not in registers for a in asked):
                    answer = struct.pack(">BB", function | 0x80, 2)
                else:
                    data = b"".join(registers[a].to_bytes(2) for a in asked)
                    answer = struct.pack(">BB", function, len(data)) + data
                writer.write(
                    struct.pack(">HHHB", transaction, 0, len(answer) + 1, unit) + answer
                )
                await writer.drain()
        except asyncio.IncompleteReadError, ConnectionError:
            pass
        finally:
            self._writers.discard(writer)
            writer.close()


@pytest.fixture
async def gateway():
    """A running gateway."""
    fake = FakeGateway()
    await fake.start()
    yield fake
    await fake.stop()


@pytest.fixture(autouse=True)
def fast_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """Do not wait two seconds for every lost answer."""
    monkeypatch.setattr(
        "custom_components.heidelberg_wallbox.link.REQUEST_TIMEOUT", 0.2
    )
    monkeypatch.setattr("modbus_connection.tmodbus.DEFAULT_TIMEOUT", 0.2, raising=False)


@pytest.fixture
async def hass(tmp_path: Path, gateway: FakeGateway):
    """A running Home Assistant that finds the integration.

    It stops before the gateway does, as control has a last word to say.
    """
    hass = HomeAssistant(str(tmp_path))
    hass.config.skip_pip = True
    loader.async_setup(hass)
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    await bootstrap.async_load_base_functionality(hass)
    integration = loader.Integration.resolve_from_root(
        hass, sys.modules["custom_components"], "heidelberg_wallbox"
    )
    assert integration
    hass.data[loader.DATA_CUSTOM_COMPONENTS] = {"heidelberg_wallbox": integration}
    yield hass
    await hass.async_stop(force=True)
