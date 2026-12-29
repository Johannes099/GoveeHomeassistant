"""Constants for the Govee H60A1 integration."""

from typing import Final

DOMAIN: Final = "govee_h60a1"
MANUFACTURER: Final = "Govee"
MODEL: Final = "H60A1"

CONF_MODEL: Final = "model"  # missing in entries from before 0.3: H60A1
CONF_ADDRESS: Final = "address"
CONF_HOST: Final = "host"
CONF_API_KEY: Final = "api_key"
CONF_DEVICE_ID: Final = "device_id"

# The lamp has 14 zones: 0-12 are the slices of the ring, 13 is the ceiling panel.
RING_ZONES: Final = tuple(range(13))
PANEL_ZONE: Final = 13
ZONE_COUNT: Final = 14
ALL_ZONES: Final = tuple(range(ZONE_COUNT))

MIN_KELVIN: Final = 2200
# Lamps with hardware 1.04.03 and newer start at 2700 K. Asking for less turns the lamp off.
MIN_KELVIN_NEW_HARDWARE: Final = 2700
NEW_HARDWARE: Final = (1, 4, 3)
MAX_KELVIN: Final = 6500
