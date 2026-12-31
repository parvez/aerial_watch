"""Distances, and which leg of a route a plane is on."""

from __future__ import annotations

from itertools import pairwise
from math import asin, atan2, cos, degrees, radians, sin, sqrt
from typing import Any

EARTH_MILES = 3958.8


def distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Miles between two points."""
    a, b = radians(lat1), radians(lat2)
    h = sin((b - a) / 2) ** 2 + cos(a) * cos(b) * sin(radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_MILES * asin(min(1, sqrt(h)))


def bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Direction from the first point to the second, in degrees."""
    a, b, d = radians(lat1), radians(lat2), radians(lon2 - lon1)
    y = sin(d) * cos(b)
    x = cos(a) * sin(b) - sin(a) * cos(b) * cos(d)
    return degrees(atan2(y, x)) % 360


def pick_leg(
    stops: list[dict[str, Any]], lat: float, lon: float, track: float | None
) -> list[dict[str, Any]] | None:
    """The leg a plane is flying, or None when the route can't be right.

    Lists of routes have mistakes and old entries. A plane far off the line
    between two airports isn't flying between them.
    """
    best: tuple[tuple[int, float], list[dict[str, Any]]] | None = None
    for start, end in pairwise(stops):
        direct = distance(start["lat"], start["lon"], end["lat"], end["lon"])
        to_go = distance(lat, lon, end["lat"], end["lon"])
        extra = distance(start["lat"], start["lon"], lat, lon) + to_go - direct
        if extra > max(60, direct * 0.2):
            continue
        turn = 0.0
        if track is not None:
            ahead = bearing(lat, lon, end["lat"], end["lon"])
            turn = abs((ahead - track + 180) % 360 - 180)
        # There and back have the same detour, so then the direction decides.
        score = (round(extra / 20), turn)
        if best is None or score < best[0]:
            best = (score, [start, end])
    return best[1] if best else None
