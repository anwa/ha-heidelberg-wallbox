"""Sessions and events, without Home Assistant around it."""

from datetime import UTC, datetime, timedelta
import json

from custom_components.heidelberg_wallbox.session import SessionTracker

START = datetime(2026, 1, 1, 18, tzinfo=UTC)
CONNECTED = {"a1": False, "a2": False, "e": None, "f": None}


class Drive:
    """Feed a tracker one poll per given number of seconds."""

    def __init__(self) -> None:
        """Start with nothing plugged in."""
        self.tracker = SessionTracker()
        self.now = START
        self.poll("a1", 100)

    def poll(self, state: str, total: float, power: int = 0, seconds: int = 10):
        """Return the names of the events of one poll."""
        self.now += timedelta(seconds=seconds)
        values = {
            "charging_state": state,
            "vehicle_connected": CONNECTED.get(state, True),
            "charging": state == "c2" and power > 0,
            "power": power,
            "energy_total": total,
        }
        self.events = self.tracker.update(self.now, values)
        return [name for name, _ in self.events]

    def restart(self) -> None:
        """Keep only what is written to disk."""
        self.tracker = SessionTracker(json.loads(json.dumps(self.tracker.as_dict())))


def test_pauses_belong_to_the_session() -> None:
    """Energy adds up over pauses, charging time leaves them out."""
    drive = Drive()
    assert drive.poll("b1", 100) == ["connected"]
    assert drive.poll("c2", 100, 6700) == ["charging_started"]
    drive.poll("c2", 101, 6900)
    assert drive.poll("b1", 101) == ["charging_stopped"]
    assert drive.events[0][1] == {"energy": 1, "reason": "wallbox"}
    drive.poll("b1", 101, seconds=3600)
    assert drive.poll("c2", 101, 4200) == ["charging_started"]
    drive.poll("c2", 103, 4200)
    assert drive.poll("b2", 103) == ["charging_stopped"]
    assert drive.events[0][1]["reason"] == "vehicle"
    assert drive.poll("a1", 103) == ["disconnected"]
    values = drive.tracker.values()
    assert values["session_energy"] == 0
    assert values["last_session_energy"] == 3
    assert values["last_session_peak_power"] == 6900
    # Twice 10 s between two polls that both saw charging.
    assert values["last_session_charging_time"] == 20
    duration = values["last_session_end"] - values["last_session_start"]
    assert duration == timedelta(seconds=3670)


def test_restart_while_charging() -> None:
    """The session goes on, and no event is made up."""
    drive = Drive()
    drive.poll("c2", 100, 6700)
    drive.restart()
    assert drive.poll("c2", 102, 6700, seconds=600) == []
    values = drive.tracker.values()
    assert (values["session_energy"], values["session_charging_time"]) == (2, 600)


def test_unplugged_during_a_restart() -> None:
    """The session is closed with the first poll."""
    drive = Drive()
    drive.poll("c2", 100, 6700)
    drive.poll("c2", 101, 6700)
    drive.restart()
    assert drive.poll("a1", 104) == []
    assert drive.tracker.values()["last_session_energy"] == 4


def test_plugged_in_without_charging() -> None:
    """The last real session is kept."""
    drive = Drive()
    drive.poll("c2", 100, 6700)
    drive.poll("a1", 105)
    drive.poll("b1", 105)
    drive.poll("a1", 105)
    assert drive.tracker.values()["last_session_energy"] == 5


def test_error_does_not_end_the_session() -> None:
    """During an error the wallbox does not know about the vehicle."""
    drive = Drive()
    drive.poll("c2", 100, 6700)
    assert drive.poll("e", 101) == ["charging_stopped", "error"]
    assert drive.poll("e", 101) == []
    assert drive.poll("c2", 101, 6700) == ["charging_started"]
    drive.poll("e", 102)
    assert drive.poll("a1", 102) == ["disconnected"]
    assert drive.tracker.values()["last_session_energy"] == 2


def test_new_wallbox_with_a_smaller_counter() -> None:
    """The energy never becomes negative."""
    drive = Drive()
    drive.poll("b1", 100)
    drive.poll("b1", 3)
    assert drive.tracker.values()["session_energy"] == 0
    drive.poll("c2", 4, 6700)
    assert drive.tracker.values()["session_energy"] == 1
