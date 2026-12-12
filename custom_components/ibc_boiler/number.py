"""Number entities for the IBC Boiler integration."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
    RestoreNumber,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_DEVICE_TYPE, DEFAULT_GAS_CALIBRATION, DEVICE_AHU, DEVICE_BOILER
from .coordinator import IBCAHUCoordinator, IBCBoilerConfigEntry, IBCBoilerCoordinator
from .entity import IBCAHUEntity, IBCBoilerEntity
from .model import ahu_setting_limits, as_int

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class IBCAHUNumberDescription(NumberEntityDescription):
    """Describes a writable AHU setting."""

    setting: str


AHU_NUMBERS: tuple[IBCAHUNumberDescription, ...] = (
    IBCAHUNumberDescription(
        key="fan_only_min_speed",
        translation_key="ahu_fan_only_min_speed",
        setting="FanOnlyMin",
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.SLIDER,
    ),
    IBCAHUNumberDescription(
        key="heat_fan_min_speed_1",
        translation_key="ahu_heat_fan_min_speed_1",
        setting="HeatFanMin1",
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.SLIDER,
    ),
    IBCAHUNumberDescription(
        key="heat_fan_min_speed_2",
        translation_key="ahu_heat_fan_min_speed_2",
        setting="HeatFanMin2",
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.SLIDER,
    ),
    IBCAHUNumberDescription(
        key="cool_fan_min_speed_1",
        translation_key="ahu_cool_fan_min_speed_1",
        setting="CoolFanMin1",
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.SLIDER,
    ),
    IBCAHUNumberDescription(
        key="cool_fan_min_speed_2",
        translation_key="ahu_cool_fan_min_speed_2",
        setting="CoolFanMin2",
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.SLIDER,
    ),
    IBCAHUNumberDescription(
        key="fan_off_delay",
        translation_key="ahu_fan_off_delay",
        setting="FanOffDelay",
        native_unit_of_measurement=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IBCBoilerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up IBC number entities."""
    coordinator = entry.runtime_data
    if entry.data.get(CONF_DEVICE_TYPE, DEVICE_BOILER) == DEVICE_AHU:
        assert isinstance(coordinator, IBCAHUCoordinator)
        async_add_entities(IBCAHUSettingNumber(coordinator, d) for d in AHU_NUMBERS)
        return
    assert isinstance(coordinator, IBCBoilerCoordinator)
    async_add_entities([IBCGasCalibrationNumber(coordinator)])


class IBCAHUSettingNumber(IBCAHUEntity, NumberEntity):
    """A fan setting stored in the AHU (minimum speeds, fan-off delay)."""

    entity_description: IBCAHUNumberDescription
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_step = 1

    def __init__(
        self, coordinator: IBCAHUCoordinator, description: IBCAHUNumberDescription
    ) -> None:
        """Initialize the number entity."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_min_value(self) -> float:
        """Lowest value the AHU accepts, given its other fan settings."""
        return ahu_setting_limits(self.entity_description.setting, self.coordinator.settings)[0]

    @property
    def native_max_value(self) -> float:
        """Highest value the AHU accepts, given its other fan settings."""
        return ahu_setting_limits(self.entity_description.setting, self.coordinator.settings)[1]

    @property
    def available(self) -> bool:
        """Available once the AHU's settings have been read."""
        settings = self.coordinator.settings
        return (
            super().available
            and settings is not None
            and self.entity_description.setting in settings
        )

    @property
    def native_value(self) -> int | None:
        """Return the value stored in the AHU."""
        settings = self.coordinator.settings or {}
        if self.entity_description.setting not in settings:
            return None
        return as_int(settings[self.entity_description.setting])

    async def async_set_native_value(self, value: float) -> None:
        """Save a new value to the AHU."""
        await self.coordinator.async_set_settings(
            {self.entity_description.setting: int(round(value))}
        )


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
