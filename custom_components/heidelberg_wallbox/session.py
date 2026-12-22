"""Follow charging sessions and notice what happens to them.

A session lasts from plugging in to unplugging, no matter how often charging
pauses. Its energy is the difference of the total counter, so it stays right
when Home Assistant restarts or the wallbox loses power in between.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Final

from .registers import Value

# Plugging in without charging does not replace the last session.
MIN_ENERGY: Final = 0.01

EVENT_CONNECTED: Final = "connected"
EVENT_CHARGING_STARTED: Final = "charging_started"
EVENT_CHARGING_STOPPED: Final = "charging_stopped"
EVENT_DISCONNECTED: Final = "disconnected"
EVENT_ERROR: Final = "error"
EVENTS: Final = [
    EVENT_CONNECTED,
    EVENT_CHARGING_STARTED,
    EVENT_CHARGING_STOPPED,
    EVENT_DISCONNECTED,
    EVENT_ERROR,
]

_ERROR_STATES: Final = {"e", "error"}
# Why charging stopped, as far as the state tells.
_STOP_REASONS: Final = {"b2": "vehicle", "b1": "wallbox", "c1": "wallbox"}

type Event = tuple[str, dict[str, Any]]


@dataclass(slots=True)
class Session:
    """One charging session. Times are ISO strings, as they are stored."""

    start: str
    start_energy: float
    energy: float = 0
    charging_time: float = 0
    peak_power: int = 0
    end: str | None = None


class SessionTracker:
    """Build sessions and events from one poll after the other."""

    def __init__(self, stored: Mapping[str, Any] | None = None) -> None:
        """Continue where the stored data ends."""
        stored = stored or {}
        self.current = Session(**data) if (data := stored.get("current")) else None
        self.last = Session(**data) if (data := stored.get("last")) else None
        # Time of the last poll, if the vehicle was charging then.
        self._charging_since_poll: str | None = stored.get("charging_since_poll")
        self._previous: Mapping[str, Value] | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return what has to survive a restart."""
        return {
            "current": asdict(self.current) if self.current else None,
            "last": asdict(self.last) if self.last else None,
            "charging_since_poll": self._charging_since_poll,
        }

    def update(self, now: datetime, values: Mapping[str, Value]) -> list[Event]:
        """Take in one poll and return what has happened since the last one."""
        # None means that the wallbox does not know, e.g. during an error.
        connected = values["vehicle_connected"]
        if connected and self.current is None:
            self.current = Session(now.isoformat(), values["energy_total"])
        if self.current:
            self._measure(self.current, now, values)
        events = self._events(values)
        if self.current and connected is False:
            self.current.end = now.isoformat()
            if self.current.energy >= MIN_ENERGY:
                self.last = self.current
            self.current = None
        self._charging_since_poll = now.isoformat() if values["charging"] else None
        self._previous = values
        return events

    def _measure(
        self, session: Session, now: datetime, values: Mapping[str, Value]
    ) -> None:
        total = values["energy_total"]
        # The counter only goes back if the wallbox was replaced.
        session.start_energy = min(session.start_energy, total)
        session.energy = round(total - session.start_energy, 3)
        if values["charging"]:
            session.peak_power = max(session.peak_power, values["power"])
            if self._charging_since_poll:
                since = datetime.fromisoformat(self._charging_since_poll)
                session.charging_time += max(0, (now - since).total_seconds())

    def _events(self, values: Mapping[str, Value]) -> list[Event]:
        """Compare with the last poll; the first one after a start tells nothing."""
        if (before := self._previous) is None:
            return []
        events: list[Event] = []
        energy = {"energy": self.current.energy if self.current else 0}
        state = values["charging_state"]
        if values["vehicle_connected"] and before["vehicle_connected"] is False:
            events.append((EVENT_CONNECTED, {}))
        if values["charging"] and not before["charging"]:
            events.append((EVENT_CHARGING_STARTED, energy))
        if before["charging"] and not values["charging"]:
            reason = _STOP_REASONS.get(state, "other")
            events.append((EVENT_CHARGING_STOPPED, {**energy, "reason": reason}))
        if state in _ERROR_STATES and before["charging_state"] not in _ERROR_STATES:
            events.append((EVENT_ERROR, {"charging_state": state}))
        # Also after an error, when the last known state is older than one poll.
        if values["vehicle_connected"] is False and self.current:
            events.append((EVENT_DISCONNECTED, energy))
        return events

    def values(self) -> dict[str, Any]:
        """Return the values for the sensors."""
        current, last = self.current, self.last
        return {
            "session_energy": current.energy if current else 0,
            "session_start": _time(current and current.start),
            "session_charging_time": round(current.charging_time) if current else 0,
            "session_peak_power": current.peak_power if current else 0,
            "last_session_energy": last.energy if last else None,
            "last_session_start": _time(last and last.start),
            "last_session_end": _time(last and last.end),
            "last_session_charging_time": round(last.charging_time) if last else None,
            "last_session_peak_power": last.peak_power if last else None,
        }


def _time(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None
