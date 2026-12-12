"""Entities for IBC AHU (hydronic air handler) devices.

The sensor and binary_sensor platforms call into here for AHU config entries.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfPressure,
    UnitOfTemperature,
)
from homeassistant.helpers.typing import StateType

from .coordinator import IBCAHUCoordinator
from .entity import IBCAHUEntity
from .model import AHU_CYCLES, AHU_FAULT_CYCLE, ahu_cycle, as_int, decode_ahu_temperature

# Cycles in which the AHU is moving air
AHU_FAN_CYCLES = frozenset({"heating", "cooling", "fan", "circulate"})


def _number(key: str, digits: int = 1) -> Callable[[dict[str, Any]], StateType]:
    def get(d: dict[str, Any]) -> float | int | None:
        value = d.get(key)
        if value is None or isinstance(value, bool):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return int(round(number)) if digits == 0 else round(number, digits)

    return get


@dataclass(frozen=True, kw_only=True)
class IBCAHUSensorDescription(SensorEntityDescription):
    """Describes an AHU sensor."""

    value_fn: Callable[[dict[str, Any]], StateType]
    # Only create the entity if the AHU reports a usable value at setup
    # (skip thermistor inputs that aren't connected).
    only_if_present: bool = False


def _temp(key: str, translation_key: str, optional: bool = True) -> IBCAHUSensorDescription:
    return IBCAHUSensorDescription(
        key=translation_key,
        translation_key=translation_key,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d, k=key: decode_ahu_temperature(d.get(k)),
        only_if_present=optional,
    )


AHU_SENSORS: tuple[IBCAHUSensorDescription, ...] = (
    IBCAHUSensorDescription(
        key="cycle",
        translation_key="ahu_cycle",
        device_class=SensorDeviceClass.ENUM,
        options=list(AHU_CYCLES),
        value_fn=lambda d: ahu_cycle(d.get("Cycle")),
    ),
    _temp("InletT", "ahu_water_inlet_temperature", optional=False),
    _temp("OutletT", "ahu_water_outlet_temperature", optional=False),
    _temp("AirInT", "ahu_air_in_temperature", optional=False),
    _temp("AirOutT", "ahu_air_out_temperature", optional=False),
    _temp("AuxAirInT", "ahu_aux_air_in_temperature"),
    _temp("OutdoorT", "ahu_outdoor_temperature"),
    _temp("CoolAirT", "ahu_cool_air_temperature"),
    _temp("AC_CoilT", "ahu_ac_coil_temperature"),
    IBCAHUSensorDescription(
        key="humidity",
        translation_key="ahu_humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_number("Humidity", 0),
        only_if_present=True,
    ),
    IBCAHUSensorDescription(
        key="barometer",
        translation_key="ahu_barometer",
        device_class=SensorDeviceClass.ATMOSPHERIC_PRESSURE,
        native_unit_of_measurement=UnitOfPressure.HPA,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_number("Barometer", 2),
        only_if_present=True,
    ),
    IBCAHUSensorDescription(
        key="fan_speed",
        translation_key="ahu_fan_speed",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_number("FanRPM", 0),
        only_if_present=True,
    ),
    IBCAHUSensorDescription(
        key="fan_duty",
        translation_key="ahu_fan_duty",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_number("FanDuty", 0),
        only_if_present=True,
    ),
    IBCAHUSensorDescription(
        key="dampers",
        translation_key="ahu_dampers",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_number("Dampers", 0),
        only_if_present=True,
    ),
    IBCAHUSensorDescription(
        key="faults",
        translation_key="ahu_faults",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: as_int(d.get("Faults")),
    ),
    IBCAHUSensorDescription(
        key="warnings",
        translation_key="ahu_warnings",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: as_int(d.get("Warnings")),
    ),
)


@dataclass(frozen=True, kw_only=True)
class IBCAHUBinarySensorDescription(BinarySensorEntityDescription):
    """Describes an AHU binary sensor."""

    is_on_fn: Callable[[dict[str, Any]], bool]


AHU_BINARY_SENSORS: tuple[IBCAHUBinarySensorDescription, ...] = (
    IBCAHUBinarySensorDescription(
        key="heating",
        translation_key="ahu_heating",
        device_class=BinarySensorDeviceClass.HEAT,
        is_on_fn=lambda d: ahu_cycle(d.get("Cycle")) == "heating",
    ),
    IBCAHUBinarySensorDescription(
        key="fan",
        translation_key="ahu_fan",
        device_class=BinarySensorDeviceClass.RUNNING,
        is_on_fn=lambda d: ahu_cycle(d.get("Cycle")) in AHU_FAN_CYCLES
        or as_int(d.get("FanRPM")) > 0,
    ),
    IBCAHUBinarySensorDescription(
        key="pump",
        translation_key="ahu_pump",
        device_class=BinarySensorDeviceClass.RUNNING,
        is_on_fn=lambda d: as_int(d.get("PumpOn")) >= 1,
    ),
    IBCAHUBinarySensorDescription(
        key="freeze_guard",
        translation_key="ahu_freeze_guard",
        device_class=BinarySensorDeviceClass.COLD,
        is_on_fn=lambda d: as_int(d.get("FreezeGuard")) >= 1,
    ),
    IBCAHUBinarySensorDescription(
        key="problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda d: as_int(d.get("Faults")) != 0
        or ahu_cycle(d.get("Cycle")) == AHU_FAULT_CYCLE,
    ),
)


def ahu_sensor_entities(coordinator: IBCAHUCoordinator) -> list[SensorEntity]:
    """Return the sensors for an AHU, skipping inputs that aren't connected."""
    data = coordinator.data or {}
    return [
        IBCAHUSensor(coordinator, description)
        for description in AHU_SENSORS
        if not description.only_if_present or description.value_fn(data) is not None
    ]


def ahu_binary_sensor_entities(
    coordinator: IBCAHUCoordinator,
) -> list[BinarySensorEntity]:
    """Return the binary sensors for an AHU."""
    return [IBCAHUBinarySensor(coordinator, d) for d in AHU_BINARY_SENSORS]


class IBCAHUSensor(IBCAHUEntity, SensorEntity):
    """A sensor reading one value from the AHU."""

    entity_description: IBCAHUSensorDescription

    def __init__(
        self, coordinator: IBCAHUCoordinator, description: IBCAHUSensorDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, f"ahu_{description.key}")
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        """Return the sensor value."""
        return self.entity_description.value_fn(self.coordinator.data or {})


class IBCAHUBinarySensor(IBCAHUEntity, BinarySensorEntity):
    """A binary sensor derived from AHU status."""

    entity_description: IBCAHUBinarySensorDescription

    def __init__(
        self,
        coordinator: IBCAHUCoordinator,
        description: IBCAHUBinarySensorDescription,
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, f"ahu_{description.key}")
        self.entity_description = description

    @property
    def is_on(self) -> bool:
        """Return true if on."""
        return self.entity_description.is_on_fn(self.coordinator.data or {})
