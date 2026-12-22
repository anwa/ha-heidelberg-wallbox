"""Constants for the Heidelberg Wallbox integration."""

from typing import Final

DOMAIN: Final = "heidelberg_wallbox"
MANUFACTURER: Final = "Heidelberg"
MODEL: Final = "Energy Control"

CONF_UNIT_ID: Final = "unit_id"

DEFAULT_PORT: Final = 502
DEFAULT_SCAN_INTERVAL: Final = 10
MIN_SCAN_INTERVAL: Final = 5
MAX_SCAN_INTERVAL: Final = 300

# Polls in a row that may fail before the entities become unavailable.
MAX_FAILED_POLLS: Final = 3
