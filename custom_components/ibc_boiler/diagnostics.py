"""Diagnostics for the IBC Boiler integration.

Lets users attach the raw boiler payloads to bug reports, which is the main way
to add support for other IBC models.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .coordinator import IBCAHUCoordinator, IBCBoilerConfigEntry

TO_REDACT = {CONF_HOST}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: IBCBoilerConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    if isinstance(coordinator, IBCAHUCoordinator):
        return {
            "entry": {
                "data": async_redact_data(dict(entry.data), TO_REDACT),
                "options": dict(entry.options),
            },
            "ahu_status": coordinator.data,
        }
    data = coordinator.data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "gas_calibration": coordinator.calibration,
        "status": data.status if data else None,
        "info": data.info if data else None,
        "runtime": data.runtime if data else None,
    }
