"""The planes around home, and the tracked ones wherever they are."""

from __future__ import annotations

from datetime import timedelta
import logging
from math import ceil
import re
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import FeedError, PlanesClient
from .const import (
    BACKGROUND_CHOICES,
    DEFAULT_BACKGROUND,
    DEFAULT_RADIUS,
    DOMAIN,
    LOST_RETRY,
    MAX_POSITION_AGE,
    MAX_RADIUS,
    MAX_TRACKED,
    MAX_TRAIL,
    MILES_PER_NM,
    MIN_RADIUS,
    ROUTES_AHEAD,
    WATCHED_INTERVAL,
)
from .geo import distance, pick_leg
from .library import Library

_LOGGER = logging.getLogger(__name__)

CODE = re.compile(r"^[0-9a-f]{6}$")
# The kinds with an icon of their own, by the category they broadcast.
KINDS = {
    "A7": "helicopter",
    "B1": "glider",
    "B2": "balloon",
    "B6": "drone",
}
EMERGENCIES = {"7500": "Hijacking", "7600": "Radio failure", "7700": "Emergency"}

type PlanesConfigEntry = ConfigEntry[PlanesCoordinator]


class TooManyTracked(Exception):
    """No more planes can be tracked."""


class PlanesCoordinator(DataUpdateCoordinator[list[dict[str, Any]]]):
    """Reads the planes. The data is a list of them, closest first."""

    config_entry: PlanesConfigEntry

    def __init__(self, hass: HomeAssistant, entry: PlanesConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=None,  # set in async_load
            # Moving the slider shows the new planes right away.
            request_refresh_debouncer=Debouncer(
                hass, _LOGGER, cooldown=1.5, immediate=True
            ),
        )
        self.library = Library(hass)
        self.radius: float = DEFAULT_RADIUS
        # Minutes between updates while no card is open. 0 is off.
        self.background = DEFAULT_BACKGROUND
        # The codes of the tracked planes, with the name to show for each.
        self.tracked: dict[str, str] = {}
        self.updated: float | None = None
        self._client = PlanesClient(async_get_clientsession(hass))
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.settings")
        self._trails: dict[str, list[list[float]]] = {}
        self._lost_until: dict[str, float] = {}
        self._watchers = 0

    async def async_load(self) -> None:
        """Read the radius, the tracked planes and the saved details."""
        await self.library.async_load()
        if data := await self._store.async_load():
            self.radius = data.get("radius", DEFAULT_RADIUS)
            self.tracked = data.get("tracked", {})
            self.background = data.get("background", DEFAULT_BACKGROUND)
        self._set_interval()

    async def async_remove_files(self) -> None:
        """Delete everything that was saved."""
        await self._store.async_remove()
        await self.library.async_remove()

    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "radius": self.radius,
                "tracked": self.tracked,
                "background": self.background,
            }
        )

    @property
    def active(self) -> bool:
        """Whether planes are being read at all right now."""
        return self._watchers > 0 or self.background > 0

    @callback
    def _set_interval(self) -> None:
        if self._watchers:
            self.update_interval = WATCHED_INTERVAL
        elif self.background:
            self.update_interval = timedelta(minutes=self.background)
        else:
            self.update_interval = None

    async def async_set_background(self, minutes: int) -> None:
        """Change how often planes are read while no card is open."""
        self.background = minutes
        self._set_interval()
        self.async_update_listeners()
        await self._async_save()
        if self.active:
            self._async_soon()

    @callback
    def async_watch(self) -> CALLBACK_TYPE:
        """A card opened: update more often until the returned function is called."""
        self._watchers += 1
        if self._watchers == 1:
            self._set_interval()
            self._async_soon()

        @callback
        def stop() -> None:
            self._watchers -= 1
            if not self._watchers:
                self._set_interval()
                # When it's off, the sensors have nothing current to say.
                self.async_update_listeners()

        return stop

    async def async_set_radius(self, miles: float) -> None:
        """Change the size of the circle."""
        self.radius = min(MAX_RADIUS, max(MIN_RADIUS, round(miles)))
        self.async_update_listeners()
        await self._async_save()
        self._async_soon()

    async def async_track(self, code: str, track: bool) -> None:
        """Start or stop tracking a plane."""
        if track:
            if code not in self.tracked and len(self.tracked) >= MAX_TRACKED:
                raise TooManyTracked
            plane = next((p for p in self.data or [] if p["hex"] == code), None)
            self.tracked[code] = plane["name"] if plane else code.upper()
            if plane:
                self._extend_trail(plane)
        else:
            self.tracked.pop(code, None)
            self._trails.pop(code, None)
            self._lost_until.pop(code, None)
        for plane in self.data or []:
            plane["tracked"] = plane["hex"] in self.tracked
        self.async_update_listeners()
        await self._async_save()
        self._async_soon()

    @callback
    def _async_soon(self) -> None:
        self.config_entry.async_create_background_task(
            self.hass, self.async_request_refresh(), f"{DOMAIN} refresh"
        )

    async def _async_update_data(self) -> list[dict[str, Any]]:
        home = (self.hass.config.latitude, self.hass.config.longitude)
        radius = self.radius
        try:
            # Only a rounded position (within about half a mile) leaves the house, so
            # the circle that's asked for is a little larger.
            found = await self._client.async_area(
                round(home[0], 2), round(home[1], 2), ceil(radius / MILES_PER_NM) + 1
            )
        except FeedError as err:
            raise UpdateFailed(f"No live aircraft: {err}") from err

        planes = {}
        for raw in found:
            if plane := self._read(raw, home):
                planes[plane["hex"]] = plane
        for code in [code for code in self.tracked if code not in planes]:
            if plane := await self._async_find(code, home):
                planes[code] = plane

        shown = [
            plane
            for plane in planes.values()
            if plane["hex"] in self.tracked
            or (plane["distance"] <= radius and not plane["ground"])
        ]
        shown.sort(key=lambda plane: plane["distance"])
        renamed = False
        for plane in shown:
            code = plane["hex"]
            plane["tracked"] = code in self.tracked
            if plane["tracked"]:
                self._extend_trail(plane)
                if self.tracked[code] != plane["name"]:
                    self.tracked[code] = plane["name"]
                    renamed = True
        if renamed:
            await self._async_save()
        self.updated = time.time()
        self._look_up(shown)
        return shown

    async def _async_find(
        self, code: str, home: tuple[float, float]
    ) -> dict[str, Any] | None:
        """Look for a tracked plane that isn't in the circle."""
        if time.monotonic() < self._lost_until.get(code, 0):
            return None
        try:
            raw = await self._client.async_plane(code)
        except FeedError as err:
            _LOGGER.debug("Looking for %s failed: %s", code, err)
            return None
        plane = self._read(raw, home) if raw else None
        if plane is None:
            self._lost_until[code] = time.monotonic() + LOST_RETRY
        return plane

    @callback
    def _look_up(self, planes: list[dict[str, Any]]) -> None:
        """Get what's shown without a tap. What's saved costs nothing."""
        wanted = [
            plane
            for i, plane in enumerate(planes)
            if i < ROUTES_AHEAD or plane["tracked"]
        ]

        def known() -> list[tuple[Any, ...]]:
            return [
                (self.library.route(plane["flight"]), self.operator(plane))
                for plane in wanted
            ]

        async def look_up() -> None:
            before = known()
            for plane in wanted:
                await self.library.async_route(plane["flight"])
                await self.library.async_airline(plane["flight"])
                if not self.operator(plane):
                    await self.library.async_plane(plane["hex"])
            if known() != before:
                self.async_update_listeners()

        if wanted:
            self.config_entry.async_create_background_task(
                self.hass, look_up(), f"{DOMAIN} details"
            )

    @callback
    def operator(self, plane: dict[str, Any]) -> str:
        """The airline, or else the owner.

        The owner of an airliner is often a bank, so the airline goes first.
        """
        return (
            self.library.airline(plane["flight"])
            or plane["owner"]
            or self.library.owner(plane["hex"])
        )

    @callback
    def _extend_trail(self, plane: dict[str, Any]) -> None:
        trail = self._trails.setdefault(plane["hex"], [])
        point = [plane["lat"], plane["lon"]]
        if not trail or trail[-1] != point:
            trail.append(point)
            del trail[:-MAX_TRAIL]

    def _read(
        self, raw: dict[str, Any], home: tuple[float, float]
    ) -> dict[str, Any] | None:
        """A plane in our own form, or None without a usable position."""
        code = raw.get("hex")
        lat, lon = _number(raw.get("lat")), _number(raw.get("lon"))
        if not isinstance(code, str) or not CODE.match(code):
            return None
        if lat is None or lon is None:
            return None
        age = _number(raw.get("seen_pos")) or 0
        if age > MAX_POSITION_AGE:
            return None
        flight = _text(raw.get("flight")).upper()
        registration = _text(raw.get("r"))
        height = raw.get("alt_baro", raw.get("alt_geom"))
        speed = _number(raw.get("gs"))
        track = _number(raw.get("track"))
        if track is None:
            track = _number(raw.get("true_heading"))
        flags = raw.get("dbFlags")
        return {
            "hex": code,
            "name": flight or registration or code.upper(),
            "flight": flight,
            "registration": registration,
            "type": _text(raw.get("desc")) or _text(raw.get("t")),
            "type_code": _text(raw.get("t")),
            "owner": _text(raw.get("ownOp")),
            "kind": KINDS.get(_text(raw.get("category")), "plane"),
            "military": isinstance(flags, int) and bool(flags & 1),
            "emergency": EMERGENCIES.get(_text(raw.get("squawk"))),
            "lat": lat,
            "lon": lon,
            "seen": time.time() - age,
            "ground": height == "ground",
            "height": _number(height),
            "climb": _number(raw.get("baro_rate", raw.get("geom_rate"))),
            "speed": None if speed is None else round(speed * MILES_PER_NM),
            "track": track,
            "distance": round(distance(*home, lat, lon), 1),
        }

    @callback
    def route(self, plane: dict[str, Any]) -> list[dict[str, Any]] | None:
        """The leg a plane is flying, when it's known."""
        stops = self.library.route(plane["flight"])
        return stops and pick_leg(stops, plane["lat"], plane["lon"], plane["track"])

    @callback
    def snapshot(self) -> dict[str, Any]:
        """Everything a card shows."""
        planes = []
        for plane in self.data or []:
            leg = self.route(plane)
            planes.append(
                {
                    **plane,
                    "airline": self.library.airline(plane["flight"]),
                    "operator": self.operator(plane),
                    "route": leg
                    and [{"code": s["code"], "city": s["city"]} for s in leg],
                    "trail": self._trails.get(plane["hex"], [])
                    if plane["tracked"]
                    else None,
                }
            )
        heard = {plane["hex"] for plane in planes}
        return {
            "home": [self.hass.config.latitude, self.hass.config.longitude],
            "radius": self.radius,
            "min_radius": MIN_RADIUS,
            "max_radius": MAX_RADIUS,
            "background": self.background,
            "background_choices": BACKGROUND_CHOICES,
            "ok": self.last_update_success,
            "updated": self.updated,
            "now": time.time(),
            "planes": planes,
            "lost": [
                {"hex": code, "name": name}
                for code, name in self.tracked.items()
                if code not in heard
            ],
        }

    async def async_details(self, code: str) -> dict[str, Any]:
        """What's known about a plane, for when it's tapped."""
        known = await self.library.async_plane(code) or {}
        plane = next((p for p in self.data or [] if p["hex"] == code), None)
        if plane and await self.library.async_route(plane["flight"]):
            self.async_update_listeners()
        return known


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return value


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
