"""The IBC Boiler integration (IBC G3 boilers and IBC AHUs)."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import IBCAHUClient, IBCBoilerClient
from .const import CONF_DEVICE_TYPE, DEVICE_AHU, DEVICE_BOILER
from .coordinator import IBCAHUCoordinator, IBCBoilerConfigEntry, IBCBoilerCoordinator

BOILER_PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SENSOR,
]
AHU_PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SENSOR,
]


def _platforms(entry: IBCBoilerConfigEntry) -> list[Platform]:
    if entry.data.get(CONF_DEVICE_TYPE, DEVICE_BOILER) == DEVICE_AHU:
        return AHU_PLATFORMS
    return BOILER_PLATFORMS


async def async_setup_entry(hass: HomeAssistant, entry: IBCBoilerConfigEntry) -> bool:
    """Set up an IBC boiler or AHU from a config entry."""
    session = async_get_clientsession(hass)
    coordinator: IBCBoilerCoordinator | IBCAHUCoordinator
    if entry.data.get(CONF_DEVICE_TYPE, DEVICE_BOILER) == DEVICE_AHU:
        coordinator = IBCAHUCoordinator(
            hass, entry, IBCAHUClient(entry.data[CONF_HOST], session)
        )
    else:
        coordinator = IBCBoilerCoordinator(
            hass, entry, IBCBoilerClient(entry.data[CONF_HOST], session)
        )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    # No update listener: the options flow (OptionsFlowWithReload) and the
    # reconfigure step reload the entry themselves. Combining a listener with
    # those reloads is an error from Home Assistant 2026.12.
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: IBCBoilerConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, _platforms(entry))
