"""The free services with the planes, their details and their routes."""

from __future__ import annotations

import asyncio
from http import HTTPStatus
import time
from typing import Any
from urllib.parse import quote

from aiohttp import ClientError, ClientSession, ClientTimeout

ADSB_FI = "https://opendata.adsb.fi/api"
ADSB_LOL = "https://api.adsb.lol"
ROUTES = "https://vrs-standing-data.adsb.lol/routes"
ADSBDB = "https://api.adsbdb.com/v0"

HEADERS = {
    "User-Agent": "aerial-watch (+https://github.com/parvez/aerial_watch)",
    "Accept": "application/json",
}
TIMEOUT = ClientTimeout(total=8)

# adsb.fi allows one request a second. The others get the same treatment.
SPACING = 1.1
# After a failure a feed is left alone: this long, doubling up to the maximum.
FIRST_PAUSE = 30
MAX_PAUSE = 300


class FeedError(Exception):
    """No service answered."""


class Feed:
    """A service with live planes, asked at most once a second."""

    def __init__(self, session: ClientSession, area: str, one: str) -> None:
        self._session = session
        self._area = area
        self._one = one
        self._lock = asyncio.Lock()
        self._next = 0.0
        self._failures = 0

    @property
    def paused(self) -> bool:
        """Whether it's being left alone after a failure."""
        return self._failures > 0 and time.monotonic() < self._next

    async def async_area(self, lat: float, lon: float, nm: int) -> list[dict[str, Any]]:
        """Read the planes around a point."""
        return await self._async_get(self._area.format(lat=lat, lon=lon, nm=nm))

    async def async_plane(self, code: str) -> list[dict[str, Any]]:
        """Read one plane, wherever it is. Empty when it isn't heard."""
        return await self._async_get(self._one.format(code=quote(code, safe="")))

    async def _async_get(self, url: str) -> list[dict[str, Any]]:
        async with self._lock:
            if self.paused:
                raise FeedError("Paused after a failure")
            await asyncio.sleep(max(0, self._next - time.monotonic()))
            try:
                data = await async_get_json(self._session, url)
                planes = data.get("ac") if isinstance(data, dict) else None
                if not isinstance(planes, list):
                    raise FeedError("No list of planes in the answer")
            except FeedError:
                pause = min(MAX_PAUSE, FIRST_PAUSE * 2**self._failures)
                self._failures = min(self._failures + 1, 10)
                self._next = time.monotonic() + pause
                raise
            self._failures = 0
            self._next = time.monotonic() + SPACING
            return [plane for plane in planes if isinstance(plane, dict)]


class PlanesClient:
    """Reads planes from adsb.fi, or from adsb.lol when that fails."""

    def __init__(self, session: ClientSession) -> None:
        self._feeds = [
            Feed(
                session,
                ADSB_FI + "/v3/lat/{lat}/lon/{lon}/dist/{nm}",
                ADSB_FI + "/v2/hex/{code}",
            ),
            Feed(
                session,
                ADSB_LOL + "/v2/lat/{lat}/lon/{lon}/dist/{nm}",
                ADSB_LOL + "/v2/hex/{code}",
            ),
        ]

    async def async_area(self, lat: float, lon: float, nm: int) -> list[dict[str, Any]]:
        """Read the planes around a point."""
        return await self._async_first("async_area", lat, lon, nm)

    async def async_plane(self, code: str) -> dict[str, Any] | None:
        """Read one plane, or None when no one hears it."""
        planes = await self._async_first("async_plane", code)
        return next((plane for plane in planes if plane.get("hex") == code), None)

    async def _async_first(self, method: str, *args: Any) -> list[dict[str, Any]]:
        errors = []
        for feed in self._feeds:
            try:
                return await getattr(feed, method)(*args)
            except FeedError as err:
                errors.append(str(err))
        raise FeedError("; ".join(errors))


async def async_get_json(session: ClientSession, url: str) -> Any:
    """Read JSON. None when the service doesn't know what's asked (404)."""
    try:
        async with session.get(url, headers=HEADERS, timeout=TIMEOUT) as response:
            if response.status == HTTPStatus.NOT_FOUND:
                return None
            if response.status != HTTPStatus.OK:
                raise FeedError(f"Answered with status {response.status}")
            return await response.json(content_type=None)
    except (ClientError, TimeoutError, ValueError) as err:
        raise FeedError(f"{type(err).__name__}: {err}") from err
