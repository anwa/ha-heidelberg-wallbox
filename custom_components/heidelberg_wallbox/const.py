"""Constants for the Heidelberg Wallbox integration."""

from typing import Final

DOMAIN: Final = "heidelberg_wallbox"
MANUFACTURER: Final = "Heidelberg"
MODEL: Final = "Energy Control"

CONF_UNIT_ID: Final = "unit_id"
CONF_CONTROL: Final = "control"
CONF_RELEASE_ENTITY: Final = "release_entity"
CONF_RELEASE_TIMEOUT: Final = "release_timeout"

DEFAULT_PORT: Final = 502
DEFAULT_SCAN_INTERVAL: Final = 10
MIN_SCAN_INTERVAL: Final = 5
MAX_SCAN_INTERVAL: Final = 300
# With control the wallbox has to hear from us before its watchdog runs out.
MAX_CONTROL_INTERVAL: Final = 30
MAX_RELEASE_TIMEOUT: Final = 3600

# Polls in a row that may fail before the entities become unavailable.
MAX_FAILED_POLLS: Final = 3
