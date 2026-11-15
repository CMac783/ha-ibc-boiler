"""Number entities for the IBC Boiler integration."""

from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DEFAULT_GAS_CALIBRATION
from .coordinator import IBCBoilerConfigEntry, IBCBoilerCoordinator
from .entity import IBCBoilerEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IBCBoilerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up IBC boiler number entities."""
    async_add_entities([IBCGasCalibrationNumber(entry.runtime_data)])


class IBCGasCalibrationNumber(IBCBoilerEntity, RestoreNumber):
    """Multiplier applied to the gas estimate, to match the gas meter."""

    _attr_translation_key = "gas_calibration"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0.5
    _attr_native_max_value = 1.5
    _attr_native_step = 0.001

    def __init__(self, coordinator: IBCBoilerCoordinator) -> None:
        """Initialize the number entity."""
        super().__init__(coordinator, "gas_calibration")
        self._value = DEFAULT_GAS_CALIBRATION

    async def async_added_to_hass(self) -> None:
        """Restore the saved calibration and hand it to the coordinator."""
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            self._value = float(last.native_value)
        self.coordinator.calibration = self._value

    @property
    def native_value(self) -> float:
        """Return the calibration factor."""
        return self._value

    async def async_set_native_value(self, value: float) -> None:
        """Set a new calibration factor."""
        self._value = value
        self.coordinator.calibration = value
        self.async_write_ha_state()
