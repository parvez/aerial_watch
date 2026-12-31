"""What's known about planes and flights, saved so nothing is asked twice."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import re
import time
from typing import Any
from urllib.parse import quote

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from .api import ADSBDB, ROUTES, FeedError, async_get_json
from .const import (
    AIRLINE_MAX_AGE,
    DOMAIN,
    MAX_SAVED,
    PLANE_MAX_AGE,
    ROUTE_MAX_AGE,
    UNKNOWN_MAX_AGE,
)

SAVE_DELAY = 60
# After a failed lookup, how long until it's tried again.
RETRY = 300
# Airline flights: three letters, then a number that can end in letters.
AIRLINE_FLIGHT = re.compile(r"^[A-Z]{3}\d[A-Z0-9]{0,4}$")

type Known = dict[str, Any] | list[dict[str, Any]] | None


class Library:
    """Details of planes and routes of flights, kept over restarts."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._session = async_get_clientsession(hass)
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.library")
        # Each one: {"d": the answer, "t": when it was asked}. In order of use.
        self._saved: dict[str, dict[str, Any]] = {
            "planes": {},
            "routes": {},
            "airlines": {},
        }
        self._asking: dict[tuple[str, str], asyncio.Future[Known]] = {}
        self._failed: dict[tuple[str, str], float] = {}
        self._few = asyncio.Semaphore(3)

    async def async_load(self) -> None:
        """Read what was saved before."""
        if data := await self._store.async_load():
            for kind, saved in self._saved.items():
                saved.update(data.get(kind, {}))

    async def async_save(self) -> None:
        """Save right away."""
        await self._store.async_save(self._saved)

    async def async_remove(self) -> None:
        """Delete the file."""
        await self._store.async_remove()

    @callback
    def route(self, flight: str) -> list[dict[str, Any]] | None:
        """The saved route of a flight, without asking."""
        entry = self._saved["routes"].get(flight)
        return entry["d"] if entry else None

    @callback
    def airline(self, flight: str) -> str:
        """The saved name of a flight's airline, without asking."""
        entry = self._saved["airlines"].get(flight[:3])
        if not entry or not entry["d"] or not AIRLINE_FLIGHT.match(flight):
            return ""
        return entry["d"]["name"]

    @callback
    def owner(self, code: str) -> str:
        """The saved owner of a plane, without asking."""
        entry = self._saved["planes"].get(code)
        return entry["d"]["owner"] if entry and entry["d"] else ""

    async def async_airline(self, flight: str) -> None:
        """Get to know the airline of a flight: SWA3205 is Southwest Airlines."""
        if AIRLINE_FLIGHT.match(flight):
            await self._async_know(
                "airlines", flight[:3], AIRLINE_MAX_AGE, self._async_ask_airline
            )

    async def async_plane(self, code: str) -> dict[str, Any] | None:
        """Details of a plane."""
        return await self._async_know(
            "planes", code, PLANE_MAX_AGE, self._async_ask_plane
        )

    async def async_route(self, flight: str) -> list[dict[str, Any]] | None:
        """The airports of a flight, in order."""
        if not AIRLINE_FLIGHT.match(flight):
            return None
        return await self._async_know(
            "routes", flight, ROUTE_MAX_AGE, self._async_ask_route
        )

    async def _async_know(
        self,
        kind: str,
        key: str,
        max_age: int,
        ask: Callable[[str], Awaitable[Known]],
    ) -> Any:
        saved = self._saved[kind]
        entry = saved.get(key)
        if entry:
            saved[key] = saved.pop(key)  # used last, so dropped last
            age = time.time() - entry["t"]
            if age < (UNKNOWN_MAX_AGE if entry["d"] is None else max_age):
                return entry["d"]
        old = entry["d"] if entry else None
        if time.monotonic() < self._failed.get((kind, key), 0):
            return old
        # Two cards asking for the same thing make one request.
        if waiting := self._asking.get((kind, key)):
            return await asyncio.shield(waiting)
        future = asyncio.get_running_loop().create_future()
        self._asking[(kind, key)] = future
        answer = old
        try:
            async with self._few:
                answer = await ask(key)
            saved.pop(key, None)
            saved[key] = {"d": answer, "t": int(time.time())}
            while len(saved) > MAX_SAVED:
                del saved[next(iter(saved))]
            self._store.async_delay_save(lambda: self._saved, SAVE_DELAY)
        except FeedError:
            # An old answer is better than none.
            self._failed = {
                k: until
                for k, until in self._failed.items()
                if until > time.monotonic()
            }
            self._failed[(kind, key)] = time.monotonic() + RETRY
        finally:
            del self._asking[(kind, key)]
            future.set_result(answer)
        return answer

    async def _async_ask_plane(self, code: str) -> dict[str, Any] | None:
        data = await async_get_json(
            self._session, f"{ADSBDB}/aircraft/{quote(code, safe='')}"
        )
        plane = _dig(data, "response", "aircraft")
        if not isinstance(plane, dict):
            return None
        return {
            "registration": _text(plane.get("registration")),
            "type": " ".join(
                filter(None, map(_text, (plane.get("manufacturer"), plane.get("type"))))
            ),
            "owner": _text(plane.get("registered_owner")),
            "country": _text(plane.get("registered_owner_country_name")),
            "photo": _link(plane.get("url_photo")),
            "thumbnail": _link(plane.get("url_photo_thumbnail")),
        }

    async def _async_ask_airline(self, code: str) -> dict[str, Any] | None:
        found = _dig(
            await async_get_json(self._session, f"{ADSBDB}/airline/{code}"), "response"
        )
        for airline in found if isinstance(found, list) else []:
            if _dig(airline, "icao") == code and (name := _text(airline.get("name"))):
                return {"name": name}
        return None

    async def _async_ask_route(self, flight: str) -> list[dict[str, Any]] | None:
        failed: FeedError | None = None
        try:
            data = await async_get_json(
                self._session, f"{ROUTES}/{flight[:2]}/{flight}.json"
            )
            if stops := _airports(
                _dig(data, "_airports"), "iata", "icao", "location", "lat", "lon"
            ):
                return stops
        except FeedError as err:
            failed = err
        data = await async_get_json(self._session, f"{ADSBDB}/callsign/{flight}")
        route = _dig(data, "response", "flightroute")
        if isinstance(route, dict) and (
            stops := _airports(
                [route.get("origin"), route.get("destination")],
                "iata_code",
                "icao_code",
                "municipality",
                "latitude",
                "longitude",
            )
        ):
            return stops
        if failed:
            raise failed  # so "unknown" isn't saved for a day
        return None


def _airports(
    items: Any, iata: str, icao: str, city: str, lat: str, lon: str
) -> list[dict[str, Any]] | None:
    """Airports in one form, whichever service they came from."""
    if not isinstance(items, list) or len(items) < 2:
        return None
    stops = []
    for item in items:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(key), int | float) for key in (lat, lon)
        ):
            return None
        stops.append(
            {
                "code": _text(item.get(iata)) or _text(item.get(icao)),
                "city": _text(item.get(city)) or _text(item.get("name")),
                "lat": item[lat],
                "lon": item[lon],
            }
        )
    return stops


def _dig(data: Any, *keys: str) -> Any:
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _link(value: Any) -> str:
    text = _text(value)
    return text if text.startswith("https://") else ""
