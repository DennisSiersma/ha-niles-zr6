"""Connection diagnostic binary sensor for the Niles ZR-6."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import NilesZR6ConfigEntry, NilesZR6Coordinator, device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NilesZR6ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the connection binary sensor."""
    coordinator = entry.runtime_data
    async_add_entities([NilesConnectionSensor(coordinator, entry)])


class NilesConnectionSensor(
    CoordinatorEntity[NilesZR6Coordinator], BinarySensorEntity
):
    """On when the last poll of the ZR-6 returned a valid response."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_has_entity_name = True
    _attr_name = "Connection"

    def __init__(self, coordinator: NilesZR6Coordinator, entry: NilesZR6ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_connection"
        self._attr_device_info = device_info(entry)

    @property
    def available(self) -> bool:
        """Always available: this sensor reports the connection state itself."""
        return True

    @property
    def is_on(self) -> bool:
        return self.coordinator.last_update_success
