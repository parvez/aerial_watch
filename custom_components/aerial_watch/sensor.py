"""How many planes there are, and the closest one."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MAX_LISTED
from .coordinator import PlanesConfigEntry
from .entity import PlanesEntity

PARALLEL_UPDATES = 0

LISTED = (
    "name",
    "registration",
    "kind",
    "type",
    "type_code",
    "height",
    "climb",
    "speed",
    "distance",
    "tracked",
    "emergency",
)
CLOSEST = ("flight", "registration", "type", "height", "speed", "distance")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PlanesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        [PlaneCount(coordinator, "in_range"), ClosestPlane(coordinator, "closest")]
    )


class PlanesSensor(PlanesEntity, SensorEntity):
    """A sensor about the planes in the circle."""

    @property
    def available(self) -> bool:
        """With updates off and no card open, the numbers would be old."""
        return super().available and self.coordinator.active

    @property
    def _inside(self) -> list[dict[str, Any]]:
        radius = self.coordinator.radius
        return [
            plane
            for plane in self.coordinator.data
            if plane["distance"] <= radius and not plane["ground"]
        ]


class PlaneCount(PlanesSensor):
    """The number of planes in the air inside the circle."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    # The list changes all the time, so it isn't kept in the history.
    _unrecorded_attributes = frozenset({"aircraft"})

    @property
    def native_value(self) -> int:
        """How many there are."""
        return len(self._inside)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The closest ones, for automations and other displays."""
        listed = []
        for plane in self._inside[:MAX_LISTED]:
            leg = self.coordinator.route(plane)
            start, end = (
                [stop["code"] or stop["city"] for stop in leg] if leg else (None, None)
            )
            listed.append(
                {key: plane[key] for key in LISTED}
                | {
                    "operator": self.coordinator.operator(plane),
                    "from": start,
                    "to": end,
                }
            )
        return {"aircraft": listed}


class ClosestPlane(PlanesSensor):
    """The plane closest to home."""

    _unrecorded_attributes = frozenset(CLOSEST)

    @property
    def native_value(self) -> str | None:
        """Its flight, or its registration."""
        return self._inside[0]["name"] if self._inside else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The rest of what's known without asking."""
        if not (inside := self._inside):
            return {}
        return {key: inside[0][key] for key in CLOSEST}
