"""Pure helpers for the IBC Boiler integration.

Nothing in this module imports Home Assistant, so it can be unit tested on its own.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
import json
from typing import Any

# The boiler reports -32766 for a temperature input with no sensor fitted.
NO_SENSOR_THRESHOLD = -32000

# 1 MBH = 1,000 BTU/h = 0.001055056 GJ/h
MBH_TO_GJ_PER_HOUR = 0.001055056

LOAD_NUMBERS = (1, 2, 3, 4)
TOTAL = "total"
OTHER = "other"

FIRING_STATUSES = frozenset({"Heating", "Igniting"})


def parse_response(text: str) -> dict[str, Any]:
    """Parse the JSON object returned by the boiler's bc2-cgi endpoint."""
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end < start:
        raise ValueError("No JSON object in boiler response")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("Boiler response is not a JSON object")
    return data


def decode_temperature(raw: Any) -> float | None:
    """Convert a raw temperature (Celsius x 4) to Celsius, or None if no sensor."""
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value <= NO_SENSOR_THRESHOLD:
        return None
    return round(value / 4, 2)


def active_loads(mask: Any) -> list[int]:
    """Return the load numbers (1-4) whose bit is set in a load bitmask."""
    try:
        value = int(mask)
    except (TypeError, ValueError):
        return []
    return [n for n in LOAD_NUMBERS if value & (1 << (n - 1))]


def load_key(number: int) -> str:
    """Return the rate/energy key for a load number."""
    return f"load_{number}"


def gas_rate(mbh: Any, calibration: float = 1.0) -> float:
    """Return the estimated gas input rate in GJ/h for a firing rate in MBH."""
    try:
        value = float(mbh)
    except (TypeError, ValueError):
        return 0.0
    if value <= 0:
        return 0.0
    return value * MBH_TO_GJ_PER_HOUR * calibration


def split_gas_rate(
    rate: float, serviced: Collection[int], configured: Collection[int]
) -> dict[str, float]:
    """Split a gas rate across the loads being serviced.

    Returns a rate for the total, each configured load, and "other". If several
    loads are serviced at once the rate is split evenly. Burner time with no load
    flagged, or for a load the user hasn't named, goes to "other".
    """
    rates = {load_key(n): 0.0 for n in configured}
    rates[OTHER] = 0.0
    rates[TOTAL] = rate
    if rate <= 0:
        return rates
    if not serviced:
        rates[OTHER] = rate
        return rates
    share = rate / len(serviced)
    for number in serviced:
        if number in configured:
            rates[load_key(number)] += share
        else:
            rates[OTHER] += share
    return rates


class GasAccumulator:
    """Turn a series of rate readings (GJ/h) into energy increments (GJ).

    Uses the left Riemann sum: each reading is assumed to hold until the next one,
    which matches how the boiler is polled. Gaps longer than ``max_gap`` seconds
    (boiler offline, Home Assistant busy) are skipped rather than guessed.
    """

    def __init__(self, max_gap: float) -> None:
        """Initialize the accumulator."""
        self.max_gap = max_gap
        self._last_time: float | None = None
        self._last_rates: dict[str, float] = {}

    def update(self, now: float, rates: Mapping[str, float]) -> dict[str, float]:
        """Record new rates at monotonic time ``now`` and return GJ used since last call."""
        increments = dict.fromkeys(rates, 0.0)
        if self._last_time is not None:
            elapsed = now - self._last_time
            if 0 < elapsed <= self.max_gap:
                hours = elapsed / 3600
                for key, rate in self._last_rates.items():
                    increments[key] = increments.get(key, 0.0) + rate * hours
        self._last_time = now
        self._last_rates = dict(rates)
        return increments


# ---------------------------------------------------------------------------
# IBC AHU (hydronic air handler)
# ---------------------------------------------------------------------------

# The AHU reports temperatures in plain Celsius. Its web page treats anything
# outside -100..100 as a disconnected thermistor (it sends 199).
AHU_TEMP_MIN = -100.0
AHU_TEMP_MAX = 100.0

AHU_MODELS = ("Undefined", "AHU800", "AHU1200", "AHU1600", "AHU2000")
AHU_CYCLES = (
    "startup",
    "initializing",
    "standby",
    "heating",
    "cooling",
    "fan",
    "circulate",
    "fault",
)
AHU_FAULT_CYCLE = "fault"


def decode_ahu_temperature(raw: Any) -> float | None:
    """Return an AHU temperature in Celsius, or None if no sensor is connected."""
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value < AHU_TEMP_MIN or value > AHU_TEMP_MAX:
        return None
    return round(value, 2)


def ahu_model(raw: Any) -> str:
    """Return the AHU model name for its model number."""
    try:
        index = int(raw)
    except (TypeError, ValueError):
        index = 0
    if not 0 <= index < len(AHU_MODELS):
        index = 0
    return AHU_MODELS[index]


def ahu_cycle(raw: Any) -> str | None:
    """Return the AHU cycle as a key (heating, fan, ...), or None if unknown.

    The AHU's web page shows any out-of-range value as Fault, so do the same.
    """
    if raw is None or isinstance(raw, bool):
        return None
    try:
        index = int(raw)
    except (TypeError, ValueError):
        return None
    if not 0 <= index < len(AHU_CYCLES):
        return AHU_FAULT_CYCLE
    return AHU_CYCLES[index]


def as_int(raw: Any, default: int = 0) -> int:
    """Return raw as an int, or default if it isn't a number."""
    if isinstance(raw, bool):
        return int(raw)
    try:
        return int(raw)
    except (TypeError, ValueError):
        try:
            return int(float(raw))
        except (TypeError, ValueError):
            return default


# AHU settings that can be changed from Home Assistant: the fan speeds and the
# fan-off delay, from the AHU's Advanced Settings page.
# key -> (min, max). Speeds are percent, the delay is seconds.
# The AHU refuses speeds below 15 % (seen on an AHU-800: 14 % refused, 15 %
# saved), which matches IBC's install guide: 150 of the AHU-800's 1000 CFM.
AHU_MIN_FAN_SPEED = 15
AHU_FAN_SETTINGS: dict[str, tuple[int, int]] = {
    "FanOnlyMin": (AHU_MIN_FAN_SPEED, 100),
    "HeatFanMin1": (AHU_MIN_FAN_SPEED, 100),
    "HeatFanMin2": (AHU_MIN_FAN_SPEED, 100),
    "CoolFanMin1": (AHU_MIN_FAN_SPEED, 100),
    "CoolFanMin2": (AHU_MIN_FAN_SPEED, 100),
    "FanOffDelay": (0, 600),
}


# Ordering rules the AHU enforces between its fan speeds (it answers
# "Success": 0 to a value that breaks them): stage 2 can't be below stage 1,
# and the fan-only speed can't be above cooling stage 1. The last one was
# found on an AHU-800 (fan only 71 % saved, 84 % refused with cool stage 1 at
# 80 %); the stage rules are from IBC's AHU install guide.
_AHU_AT_MOST = {
    "FanOnlyMin": "CoolFanMin1",
    "HeatFanMin1": "HeatFanMin2",
    "CoolFanMin1": "CoolFanMin2",
}
_AHU_AT_LEAST = {
    "HeatFanMin2": "HeatFanMin1",
    "CoolFanMin1": "FanOnlyMin",
    "CoolFanMin2": "CoolFanMin1",
}

# Plain names for messages
AHU_SETTING_NAMES = {
    "FanOnlyMin": "fan only minimum speed",
    "HeatFanMin1": "heat stage 1 minimum fan speed",
    "HeatFanMin2": "heat stage 2 minimum fan speed",
    "CoolFanMin1": "cool stage 1 minimum fan speed",
    "CoolFanMin2": "cool stage 2 minimum fan speed",
    "FanOffDelay": "fan off delay",
}


def ahu_setting_limits(key: str, settings: Mapping[str, Any] | None) -> tuple[int, int]:
    """Return the (min, max) the AHU will accept for a fan setting right now."""
    low, high = AHU_FAN_SETTINGS[key]
    settings = settings or {}
    if (other := _AHU_AT_MOST.get(key)) and other in settings:
        high = max(low, min(high, as_int(settings[other], high)))
    if (other := _AHU_AT_LEAST.get(key)) and other in settings:
        low = min(high, max(low, as_int(settings[other], low)))
    return low, high


def ahu_save_payload(values: Mapping[str, Any]) -> str:
    """Build the JSON the AHU's own settings page sends to save settings.

    The AHU firmware has a fussy parser: sent as compact JSON it misreads the
    first value, so this keeps the page's exact spacing. Only known fan
    settings are accepted, as whole numbers within their range.
    """
    if not values:
        raise ValueError("Nothing to save")
    parts: list[str] = []
    for key, raw in values.items():
        if key not in AHU_FAN_SETTINGS:
            raise ValueError(f"{key} is not a writable AHU setting")
        if isinstance(raw, bool):
            raise ValueError(f"{key} must be a number")
        number = float(raw)
        if number != int(number):
            raise ValueError(f"{key} must be a whole number")
        low, high = AHU_FAN_SETTINGS[key]
        if not low <= number <= high:
            raise ValueError(f"{key} must be between {low} and {high}")
        parts.append(f' "{key}": {int(number)}')
    return '{ "object": "Settings", "request": "save", ' + ", ".join(parts) + " }"


def ahu_save_succeeded(response: Mapping[str, Any], sent: int) -> bool:
    """Return True if the AHU says it saved every value sent.

    The AHU answers {"requested": "save", "Success": n}, n being how many
    values it stored.
    """
    return response.get("requested") == "save" and as_int(response.get("Success"), -1) == sent


def thermostat_auto_fan_mode(fan_modes: Collection[Any], current: Any) -> str | None:
    """Return the thermostat fan mode to switch to briefly to restart the fan call.

    The AHU only reads its fan-only speed when a fan call starts. A thermostat
    holding the fan on (fan mode "on", "Low"...) never restarts it, so after a
    change the fan is put on its auto mode for a moment and then back.
    Returns None when the fan isn't held on (it's already on an auto mode) or
    the thermostat has no auto fan mode.
    """
    if not isinstance(current, str) or "auto" in current.lower():
        return None
    autos = [m for m in fan_modes if isinstance(m, str) and "auto" in m.lower()]
    if not autos:
        return None
    exact = [m for m in autos if m.lower() == "auto"]
    return exact[0] if exact else autos[0]


def ahu_fan_stopped(status: Mapping[str, Any]) -> bool:
    """True when the AHU's fan has stopped (standby, or no duty and no RPM)."""
    if ahu_cycle(status.get("Cycle")) == "standby":
        return True
    return as_int(status.get("FanDuty"), -1) == 0 and as_int(status.get("FanRPM"), -1) == 0
