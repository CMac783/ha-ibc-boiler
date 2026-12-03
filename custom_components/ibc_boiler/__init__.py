"""The IBC Boiler integration."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import IBCBoilerClient
from .coordinator import IBCBoilerConfigEntry, IBCBoilerCoordinator

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.NUMBER, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: IBCBoilerConfigEntry) -> bool:
    """Set up an IBC boiler from a config entry."""
    client = IBCBoilerClient(entry.data[CONF_HOST], async_get_clientsession(hass))
    coordinator = IBCBoilerCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    # No update listener: the options flow (OptionsFlowWithReload) and the
    # reconfigure step reload the entry themselves. Combining a listener with
    # those reloads is an error from Home Assistant 2026.12.
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: IBCBoilerConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
