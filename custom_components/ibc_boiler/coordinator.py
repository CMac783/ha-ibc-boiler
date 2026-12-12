"""Data update coordinator for the IBC Boiler integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import IBCAHUClient, IBCBoilerClient, IBCBoilerError
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_GAS_CALIBRATION,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    INFO_REFRESH,
    RETRY_REFRESH,
    RUNTIME_REFRESH,
    configured_loads,
)
from .model import GasAccumulator, active_loads, gas_rate, split_gas_rate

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
    """Poll an IBC AHU (hydronic fan coil)."""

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

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the AHU's live status."""
        try:
            return await self.client.async_get_status()
        except IBCBoilerError as err:
            raise UpdateFailed(str(err)) from err
