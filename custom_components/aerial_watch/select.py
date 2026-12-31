"""How often planes are read while no card is open."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import BACKGROUND_CHOICES
from .coordinator import PlanesConfigEntry
from .entity import PlanesEntity

PARALLEL_UPDATES = 0

OPTIONS = {("off" if not m else f"{m}_min"): m for m in BACKGROUND_CHOICES}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PlanesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the choice."""
    async_add_entities([Background(entry.runtime_data, "background")])


class Background(PlanesEntity, SelectEntity):
    """Off, or a number of minutes."""

    _attr_entity_category = EntityCategory.CONFIG

    @property
    def options(self) -> list[str]:
        """The choices."""
        return list(OPTIONS)

    @property
    def available(self) -> bool:
        """It can be changed while the feeds are down."""
        return True

    @property
    def current_option(self) -> str:
        """The choice."""
        minutes = self.coordinator.background
        return next(key for key, value in OPTIONS.items() if value == minutes)

    async def async_select_option(self, option: str) -> None:
        """Change it."""
        await self.coordinator.async_set_background(OPTIONS[option])
