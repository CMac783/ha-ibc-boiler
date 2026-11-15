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

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: IBCBoilerConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(
    hass: HomeAssistant, entry: IBCBoilerConfigEntry
) -> None:
    """Reload when options (load names, polling interval) change."""
    await hass.config_entries.async_reload(entry.entry_id)
