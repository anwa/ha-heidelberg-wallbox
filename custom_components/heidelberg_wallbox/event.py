"""What happens at the wallbox, as an event entity."""

from __future__ import annotations

from homeassistant.components.event import EventEntity, EventEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import WallboxConfigEntry
from .entity import WallboxEntity
from .session import EVENTS

# The coordinator does all the reading.
PARALLEL_UPDATES = 0

SESSION_EVENT = EventEntityDescription(
    key="session", translation_key="session", event_types=EVENTS
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WallboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the event entity."""
    async_add_entities([WallboxEvent(entry.runtime_data, SESSION_EVENT)])


class WallboxEvent(WallboxEntity, EventEntity):
    """Plugged in, charging, stopped, unplugged or error."""

    @callback
    def _handle_coordinator_update(self) -> None:
        """Write one state per event, so that automations see each of them."""
        for event_type, attributes in self.coordinator.events:
            self._trigger_event(event_type, attributes)
            self.async_write_ha_state()
        if not self.coordinator.events:
            super()._handle_coordinator_update()
