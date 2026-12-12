"""Binary sensors for the IBC Boiler integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .ahu import ahu_binary_sensor_entities
from .coordinator import (
    IBCAHUCoordinator,
    IBCBoilerConfigEntry,
    IBCBoilerCoordinator,
    IBCBoilerData,
)
from .entity import IBCBoilerEntity
from .model import FIRING_STATUSES

PARALLEL_UPDATES = 0


def _as_int(value: object) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def _has_problem(data: IBCBoilerData) -> bool:
    status = data.status
    errors = str(status.get("Errors", "None")).strip()
    return (
        errors not in ("None", "")
        or _as_int(status.get("MajorError")) != 0
        or _as_int(status.get("MinorError")) != 0
        or _as_int(status.get("SystemError")) != 0
    )


@dataclass(frozen=True, kw_only=True)
class IBCBinarySensorDescription(BinarySensorEntityDescription):
    """Describes an IBC boiler binary sensor."""

    is_on_fn: Callable[[IBCBoilerData], bool]


BINARY_SENSORS: tuple[IBCBinarySensorDescription, ...] = (
    IBCBinarySensorDescription(
        key="burner",
        translation_key="burner",
        device_class=BinarySensorDeviceClass.HEAT,
        is_on_fn=lambda d: str(d.status.get("Status")) in FIRING_STATUSES,
    ),
    IBCBinarySensorDescription(
        key="problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=_has_problem,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IBCBoilerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up IBC boiler binary sensors."""
    coordinator = entry.runtime_data
    if isinstance(coordinator, IBCAHUCoordinator):
        async_add_entities(ahu_binary_sensor_entities(coordinator))
        return
    entities: list[BinarySensorEntity] = [
        IBCBoilerBinarySensor(coordinator, description) for description in BINARY_SENSORS
    ]
    entities.extend(
        IBCLoadActiveSensor(coordinator, number, name)
        for number, name in coordinator.loads.items()
    )
    async_add_entities(entities)


class IBCBoilerBinarySensor(IBCBoilerEntity, BinarySensorEntity):
    """A binary sensor derived from boiler status."""

    entity_description: IBCBinarySensorDescription

    def __init__(
        self,
        coordinator: IBCBoilerCoordinator,
        description: IBCBinarySensorDescription,
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool:
        """Return true if on."""
        return self.entity_description.is_on_fn(self.coordinator.data)


class IBCLoadActiveSensor(IBCBoilerEntity, BinarySensorEntity):
    """On while the boiler is servicing a given load."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_translation_key = "load_active"

    def __init__(
        self, coordinator: IBCBoilerCoordinator, number: int, name: str
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, f"load_{number}_active")
        self._number = number
        self._attr_translation_placeholders = {"load": name}

    @property
    def is_on(self) -> bool:
        """Return true while this load is being serviced."""
        return self._number in self.coordinator.data.serviced
