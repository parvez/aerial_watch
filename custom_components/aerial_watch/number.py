"""The radius, for automations and other cards."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MAX_RADIUS, MIN_RADIUS
from .coordinator import PlanesConfigEntry
from .entity import PlanesEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PlanesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the radius."""
    async_add_entities([Radius(entry.runtime_data, "radius")])


class Radius(PlanesEntity, NumberEntity):
    """The size of the circle."""

    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = MIN_RADIUS
    _attr_native_max_value = MAX_RADIUS
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfLength.MILES

    @property
    def available(self) -> bool:
        """It can be changed while the feeds are down."""
        return True

    @property
    def native_value(self) -> float:
        """The radius in miles."""
        return self.coordinator.radius

    async def async_set_native_value(self, value: float) -> None:
        """Change it."""
        await self.coordinator.async_set_radius(value)
