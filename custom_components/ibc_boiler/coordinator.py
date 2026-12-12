"""Data update coordinator for the IBC Boiler integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
import asyncio
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .api import IBCAHUClient, IBCBoilerClient, IBCBoilerError
from .const import (
    AHU_SETTINGS_REFRESH,
    CONF_SCAN_INTERVAL,
    DEFAULT_GAS_CALIBRATION,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    INFO_REFRESH,
    RETRY_REFRESH,
    RUNTIME_REFRESH,
    configured_loads,
)
from .model import (
    GasAccumulator,
    active_loads,
    AHU_SETTING_NAMES,
    ahu_setting_limits,
    gas_rate,
    split_gas_rate,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class IBCBoilerData:
    """Snapshot of everything read from the boiler."""

    status: dict[str, Any]
    info: dict[str, Any] | None
    runtime: dict[str, Any] | None
    serviced: list[int]
    gas_rates: dict[str, float]
    gas_increments: dict[str, float] = field(default_factory=dict)


type IBCBoilerConfigEntry = ConfigEntry[IBCBoilerCoordinator | IBCAHUCoordinator]


class IBCBoilerCoordinator(DataUpdateCoordinator[IBCBoilerData]):
    """Poll the boiler and work out gas use."""

    config_entry: IBCBoilerConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: IBCBoilerConfigEntry,
        client: IBCBoilerClient,
    ) -> None:
        """Initialize the coordinator."""
        interval = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        self.loads = configured_loads(entry.options)
        self.calibration = DEFAULT_GAS_CALIBRATION
        self._accumulator = GasAccumulator(max_gap=max(120, interval * 6))
        self._info: dict[str, Any] | None = None
        self._runtime: dict[str, Any] | None = None
        self._info_due = 0.0
        self._runtime_due = 0.0

    async def _async_update_data(self) -> IBCBoilerData:
        """Fetch the latest data from the boiler."""
        try:
            status = await self.client.async_get_status()
        except IBCBoilerError as err:
            raise UpdateFailed(str(err)) from err

        now = time.monotonic()

        if now >= self._info_due:
            try:
                self._info = await self.client.async_get_info()
                self._info_due = now + INFO_REFRESH
            except IBCBoilerError as err:
                _LOGGER.debug("Could not read boiler info: %s", err)
                self._info_due = now + RETRY_REFRESH

        if now >= self._runtime_due:
            try:
                self._runtime = await self.client.async_get_runtime()
                self._runtime_due = now + RUNTIME_REFRESH
            except IBCBoilerError as err:
                _LOGGER.debug("Could not read boiler run-time counters: %s", err)
                self._runtime_due = now + RETRY_REFRESH

        serviced = active_loads(status.get("Servicing"))
        rates = split_gas_rate(
            gas_rate(status.get("MBH"), self.calibration), serviced, self.loads
        )
        increments = self._accumulator.update(now, rates)

        return IBCBoilerData(
            status=status,
            info=self._info,
            runtime=self._runtime,
            serviced=serviced,
            gas_rates=rates,
            gas_increments=increments,
        )


class IBCAHUCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Poll an IBC AHU."""

    config_entry: IBCBoilerConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: IBCBoilerConfigEntry,
        client: IBCAHUClient,
    ) -> None:
        """Initialize the coordinator."""
        interval = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_ahu",
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        # The AHU's stored settings (fan speeds...), or None until read
        self.settings: dict[str, Any] | None = None
        self._settings_due = 0.0
        self._save_lock = asyncio.Lock()

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the AHU's live status, and its settings every few minutes."""
        try:
            status = await self.client.async_get_status()
        except IBCBoilerError as err:
            raise UpdateFailed(str(err)) from err

        now = time.monotonic()
        if now >= self._settings_due:
            try:
                self.settings = await self.client.async_get_settings()
                self._settings_due = now + AHU_SETTINGS_REFRESH
            except IBCBoilerError as err:
                _LOGGER.debug("Could not read AHU settings: %s", err)
                self._settings_due = now + RETRY_REFRESH
        return status

    async def async_set_settings(self, values: dict[str, int]) -> None:
        """Save fan settings to the AHU, then read them back."""
        async with self._save_lock:
            for key, value in values.items():
                low, high = ahu_setting_limits(key, self.settings)
                if not low <= value <= high:
                    raise ServiceValidationError(
                        f"The AHU only accepts {low} to {high} for its "
                        f"{AHU_SETTING_NAMES.get(key, key)} with its other fan "
                        f"settings as they are now (asked for {value}). Fan only "
                        "can't be above cool stage 1, and stage 2 speeds can't be "
                        "below stage 1."
                    )
            try:
                await self.client.async_save_settings(values)
            except IBCBoilerError as err:
                names = ", ".join(
                    f"{AHU_SETTING_NAMES.get(k, k)} {v}" for k, v in values.items()
                )
                raise HomeAssistantError(
                    f"The AHU refused {names}: it rejects values outside the "
                    f"range it allows. ({err})"
                ) from err
            try:
                self.settings = await self.client.async_get_settings()
            except IBCBoilerError as err:
                # Saved, but the read-back failed: show what was sent.
                _LOGGER.debug("Could not re-read AHU settings: %s", err)
                self.settings = {**(self.settings or {}), **values}
            self._settings_due = time.monotonic() + AHU_SETTINGS_REFRESH
        self.async_update_listeners()
