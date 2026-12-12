"""Sensors for the IBC Boiler integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    EntityCategory,
    UnitOfEnergy,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .ahu import ahu_sensor_entities
from .coordinator import (
    IBCAHUCoordinator,
    IBCBoilerConfigEntry,
    IBCBoilerCoordinator,
    IBCBoilerData,
)
from .entity import IBCBoilerEntity
from .model import OTHER, TOTAL, decode_temperature, load_key

PARALLEL_UPDATES = 0

# Gas totals are reported to the nearest MJ (0.001 GJ)
GAS_ENERGY_DECIMALS = 3


def _raw(key: str) -> Callable[[dict[str, Any]], Any]:
    return lambda d: d.get(key)


def _number(key: str, digits: int = 1) -> Callable[[dict[str, Any]], Any]:
    def get(d: dict[str, Any]) -> float | None:
        value = d.get(key)
        try:
            return round(float(value), digits)
        except (TypeError, ValueError):
            return None

    return get


def _temperature(key: str) -> Callable[[dict[str, Any]], Any]:
    return lambda d: decode_temperature(d.get(key))


@dataclass(frozen=True, kw_only=True)
class IBCSensorDescription(SensorEntityDescription):
    """Describes a sensor read from one of the boiler's data blocks."""

    source: str = "status"  # "status" or "runtime"
    value_fn: Callable[[dict[str, Any]], StateType]
    # Only create the entity if the boiler reports a usable value at setup
    # (e.g. skip temperature inputs with no sensor fitted).
    only_if_present: bool = False


def _temp(key: str, translation_key: str, optional: bool = False) -> IBCSensorDescription:
    return IBCSensorDescription(
        key=translation_key,
        translation_key=translation_key,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_temperature(key),
        only_if_present=optional,
    )


def _pressure(key: str, translation_key: str) -> IBCSensorDescription:
    return IBCSensorDescription(
        key=translation_key,
        translation_key=translation_key,
        device_class=SensorDeviceClass.PRESSURE,
        native_unit_of_measurement=UnitOfPressure.PSI,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_number(key),
    )


SENSORS: tuple[IBCSensorDescription, ...] = (
    IBCSensorDescription(key="status", translation_key="status", value_fn=_raw("Status")),
    IBCSensorDescription(
        key="firing_rate",
        translation_key="firing_rate",
        native_unit_of_measurement="MBH",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_number("MBH", 0),
    ),
    _temp("SupplyT", "supply_temperature"),
    _temp("ReturnT", "return_temperature"),
    _temp("TargetT", "target_temperature"),
    _temp("StackT", "stack_temperature", optional=True),
    _temp("OutdoorT", "outdoor_temperature", optional=True),
    _temp("IndoorT", "indoor_temperature", optional=True),
    _temp("AirT", "air_temperature", optional=True),
    _temp("SecondaryT", "secondary_temperature", optional=True),
    _temp("TankT", "tank_temperature", optional=True),
    _pressure("InletPressure", "inlet_pressure"),
    _pressure("OutletPressure", "outlet_pressure"),
    _pressure("DeltaPressure", "delta_pressure"),
    IBCSensorDescription(
        key="cycles",
        translation_key="cycles",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=_raw("Cycles"),
    ),
    IBCSensorDescription(key="errors", translation_key="errors", value_fn=_raw("Errors")),
    IBCSensorDescription(
        key="warnings", translation_key="warnings", value_fn=_raw("Warnings")
    ),
    IBCSensorDescription(
        key="major_error",
        translation_key="major_error",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_raw("MajorError"),
    ),
    IBCSensorDescription(
        key="minor_error",
        translation_key="minor_error",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_raw("MinorError"),
    ),
    IBCSensorDescription(
        key="system_error",
        translation_key="system_error",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_raw("SystemError"),
    ),
    IBCSensorDescription(
        key="burner_hours",
        translation_key="burner_hours",
        source="runtime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=_raw("BurnerOnHrs"),
        only_if_present=True,
    ),
    IBCSensorDescription(
        key="power_on_hours",
        translation_key="power_on_hours",
        source="runtime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_raw("PowerOnHrs"),
        only_if_present=True,
    ),
    IBCSensorDescription(
        key="starts",
        translation_key="starts",
        source="runtime",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=_raw("Starts"),
        only_if_present=True,
    ),
)


def _block(data: IBCBoilerData, source: str) -> dict[str, Any]:
    return (data.runtime if source == "runtime" else data.status) or {}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IBCBoilerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up IBC boiler sensors."""
    coordinator = entry.runtime_data
    if isinstance(coordinator, IBCAHUCoordinator):
        async_add_entities(ahu_sensor_entities(coordinator))
        return
    data = coordinator.data

    entities: list[SensorEntity] = [
        IBCBoilerSensor(coordinator, description)
        for description in SENSORS
        if not description.only_if_present
        or description.value_fn(_block(data, description.source)) is not None
    ]
    entities.append(IBCServicingSensor(coordinator))
    entities.append(IBCGasRateSensor(coordinator))
    entities.append(IBCGasEnergySensor(coordinator, TOTAL, "gas_energy"))
    entities.extend(
        IBCGasEnergySensor(coordinator, load_key(number), "load_gas_energy", name)
        for number, name in coordinator.loads.items()
    )
    entities.append(IBCGasEnergySensor(coordinator, OTHER, "other_gas_energy"))
    async_add_entities(entities)


class IBCBoilerSensor(IBCBoilerEntity, SensorEntity):
    """A sensor reading one value from the boiler."""

    entity_description: IBCSensorDescription

    def __init__(
        self, coordinator: IBCBoilerCoordinator, description: IBCSensorDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        """Return the sensor value."""
        block = _block(self.coordinator.data, self.entity_description.source)
        return self.entity_description.value_fn(block)


class IBCServicingSensor(IBCBoilerEntity, SensorEntity):
    """Which loads the boiler is currently servicing, by name."""

    _attr_translation_key = "servicing"

    def __init__(self, coordinator: IBCBoilerCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, "servicing")

    @property
    def native_value(self) -> str:
        """Return the serviced load names, or Idle."""
        names = [
            self.coordinator.loads.get(number, f"Load {number}")
            for number in self.coordinator.data.serviced
        ]
        return ", ".join(names) if names else "Idle"


class IBCGasRateSensor(IBCBoilerEntity, SensorEntity):
    """Estimated gas input rate."""

    _attr_translation_key = "gas_rate"
    _attr_native_unit_of_measurement = "GJ/h"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 4

    def __init__(self, coordinator: IBCBoilerCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, "gas_rate")

    @property
    def native_value(self) -> float:
        """Return the gas rate in GJ/h (0.0001 GJ/h is about 0.1 MBH)."""
        return round(self.coordinator.data.gas_rates.get(TOTAL, 0.0), 4)


class IBCGasEnergySensor(IBCBoilerEntity, RestoreSensor):
    """Running total of estimated gas used, in GJ."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.GIGA_JOULE
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 3

    def __init__(
        self,
        coordinator: IBCBoilerCoordinator,
        rate_key: str,
        translation_key: str,
        load_name: str | None = None,
    ) -> None:
        """Initialize the sensor."""
        unique_key = "gas_energy" if rate_key == TOTAL else f"{rate_key}_gas_energy"
        super().__init__(coordinator, unique_key)
        self._rate_key = rate_key
        self._attr_translation_key = translation_key
        if load_name is not None:
            self._attr_translation_placeholders = {"load": load_name}
        self._total = 0.0

    async def async_added_to_hass(self) -> None:
        """Restore the running total."""
        await super().async_added_to_hass()
        last = await self.async_get_last_sensor_data()
        if last is not None and last.native_value is not None:
            try:
                self._total = float(last.native_value)
            except (TypeError, ValueError):
                self._total = 0.0

    @callback
    def _handle_coordinator_update(self) -> None:
        """Add the gas used since the last reading."""
        self._total += self.coordinator.data.gas_increments.get(self._rate_key, 0.0)
        super()._handle_coordinator_update()

    @property
    def native_value(self) -> float:
        """Return the total in GJ, to the nearest MJ.

        The total is kept to full precision internally, but reported to
        0.001 GJ: at 10-second polling a finer state changes on every poll
        while the burner fires, which fills the recorder database for no
        useful gain (gas is billed by the GJ).
        """
        return round(self._total, GAS_ENERGY_DECIMALS)
