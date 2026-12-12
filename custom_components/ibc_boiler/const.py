"""Constants for the IBC Boiler integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .model import LOAD_NUMBERS

DOMAIN = "ibc_boiler"
MANUFACTURER = "IBC Technologies"
DEFAULT_TITLE = "IBC Boiler"
DEFAULT_AHU_TITLE = "IBC AHU"

# Which kind of IBC device a config entry is. Entries made before 0.2.0 have
# no device type and are boilers.
CONF_DEVICE_TYPE = "device_type"
DEVICE_BOILER = "boiler"
DEVICE_AHU = "ahu"

CONF_SCAN_INTERVAL = "scan_interval"
DEFAULT_SCAN_INTERVAL = 10
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 300

# How often to refresh the slower-changing requests (seconds)
INFO_REFRESH = 6 * 3600
RUNTIME_REFRESH = 600
RETRY_REFRESH = 300

# bc2-cgi object_request numbers
REQ_RUNTIME = 6  # run-time counters (burner hours, starts...)
REQ_INFO = 11  # model, firmware
REQ_STATUS = 19  # live status (temperatures, pressures, firing rate, loads)

DEFAULT_GAS_CALIBRATION = 1.0

# AHU cgi-bin objects
AHU_STATUS_OBJECT = "StatusFull"
AHU_SETTINGS_OBJECT = "Settings"
# How often to re-read the AHU's settings (seconds); they rarely change.
AHU_SETTINGS_REFRESH = 300

# AHU option: the thermostat whose fan call runs the AHU. When set, the fan
# call is restarted after a fan-only speed change so the AHU applies it.
CONF_FAN_THERMOSTAT = "fan_thermostat"
# How long to wait for the AHU to stop when the fan call is dropped (seconds)
FAN_RESTART_TIMEOUT = 60
FAN_RESTART_POLL = 3


def load_name_key(number: int) -> str:
    """Return the options key holding the name of a load."""
    return f"load_{number}_name"


DEFAULT_OPTIONS: dict[str, Any] = {
    CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
    **{load_name_key(n): f"Load {n}" for n in LOAD_NUMBERS},
}


def configured_loads(options: Mapping[str, Any]) -> dict[int, str]:
    """Return {load number: name} for the loads the user has named."""
    loads: dict[int, str] = {}
    for number in LOAD_NUMBERS:
        name = str(options.get(load_name_key(number)) or "").strip()
        if name:
            loads[number] = name
    return loads
