"""Base entities for the IBC Boiler integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import IBCAHUCoordinator, IBCBoilerCoordinator
from .model import ahu_model


class IBCBoilerEntity(CoordinatorEntity[IBCBoilerCoordinator]):
    """An entity belonging to the boiler device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: IBCBoilerCoordinator, key: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        # entry_id (not the host) so changing the boiler's IP keeps history
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        info = coordinator.data.info or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer=MANUFACTURER,
            model=str(info.get("model") or "G3 boiler").strip(),
            sw_version=str(info["fwversion"]).strip() if info.get("fwversion") else None,
            name=entry.title,
            configuration_url=f"http://{coordinator.client.host}",
        )


class IBCAHUEntity(CoordinatorEntity[IBCAHUCoordinator]):
    """An entity belonging to an AHU (fan coil) device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: IBCAHUCoordinator, key: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        data = coordinator.data or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer=MANUFACTURER,
            model=ahu_model(data.get("Model")),
            name=entry.title,
            configuration_url=f"http://{coordinator.client.host}",
        )
