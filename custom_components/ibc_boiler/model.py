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
