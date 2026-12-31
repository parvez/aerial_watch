"""Tests for reading, tracking and saving planes."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.aerial_watch.const import (
    DOMAIN,
    WATCHED_INTERVAL,
)
from custom_components.aerial_watch.coordinator import TooManyTracked
from custom_components.aerial_watch.geo import pick_leg

from .conftest import plane, set_up, update

FI_AREA = r"adsb\.fi/api/v3/"
FI_ONE = r"adsb\.fi/api/v2/hex/"
LOL = r"api\.adsb\.lol/"
ROUTES = r"vrs-standing-data"
AIRCRAFT = r"adsbdb\.com/v0/aircraft/"

SELECT = "select.aerial_watch_update_when_closed"
COUNT = "sensor.aerial_watch_aircraft_in_range"

SFO = {"code": "SFO", "city": "San Francisco", "lat": 37.619, "lon": -122.375}
DEN = {"code": "DEN", "city": "Denver", "lat": 39.856, "lon": -104.674}
ROUTE = {
    "_airports": [
        {"iata": s["code"], "location": s["city"], "lat": s["lat"], "lon": s["lon"]}
        for s in (SFO, DEN)
    ]
}
DETAILS = {
    "response": {
        "aircraft": {
            "manufacturer": "Boeing",
            "type": "737-800",
            "registered_owner": "Test Air",
            "url_photo": "https://photos.example/1.jpg",
            "url_photo_thumbnail": "javascript:alert(1)",
        }
    }
}


async def test_only_planes_in_the_circle(hass: HomeAssistant, sky, entry) -> None:
    """Far, parked and unusable planes are left out, and the closest is first."""
    sky.planes(
        plane("aaaaa2", 37.90, -122.42),
        plane("aaaaa1", 37.80, -122.42),
        plane("aaaaa3", 38.60, -122.42),
        plane("aaaaa4", 37.78, -122.42, alt_baro="ground"),
        plane("aaaaa5", 37.78, -122.42, seen_pos=300),
        plane("~aaaa6", 37.78, -122.42),
        {"hex": "aaaaa7"},
        "junk",
    )
    coordinator = await set_up(hass, entry)
    assert [p["hex"] for p in coordinator.data] == ["aaaaa1", "aaaaa2"]
    assert coordinator.data[0]["name"] == "TST1"
    assert coordinator.data[0]["speed"] == 345
    assert hass.states.get("sensor.aerial_watch_aircraft_in_range").state == "2"
    closest = hass.states.get("sensor.aerial_watch_closest_aircraft")
    assert closest.state == "TST1"
    assert closest.attributes["height"] == 8000


async def test_home_is_rounded(hass: HomeAssistant, sky, entry) -> None:
    """The exact location of the house isn't sent."""
    await set_up(hass, entry)
    assert sky.asked(FI_AREA) == [
        "https://opendata.adsb.fi/api/v3/lat/37.77/lon/-122.42/dist/23"
    ]


async def test_backup_feed(hass: HomeAssistant, sky, entry) -> None:
    """When adsb.fi fails, adsb.lol is asked, and adsb.fi gets a rest."""
    sky.answer(FI_AREA, status=429)
    sky.answer(LOL, json={"ac": [plane("aaaaa1", 37.8, -122.42)]})
    coordinator = await set_up(hass, entry)
    await update(hass, coordinator)
    assert len(coordinator.data) == 1
    assert len(sky.asked(FI_AREA)) == 1
    assert len(sky.asked(LOL)) == 2


async def test_everything_down(hass: HomeAssistant, sky, entry) -> None:
    """The last planes stay, marked as old, and it recovers."""
    sky.planes(plane("aaaaa1", 37.8, -122.42))
    coordinator = await set_up(hass, entry)
    with patch("custom_components.aerial_watch.api.FIRST_PAUSE", 0):
        sky.answer(FI_AREA, exc=TimeoutError())
        sky.answer(LOL, status=500)
        await update(hass, coordinator)
        assert coordinator.snapshot()["ok"] is False
        assert len(coordinator.snapshot()["planes"]) == 1
        sky.planes()
        await update(hass, coordinator)
    assert coordinator.snapshot()["ok"] is True


async def test_not_ready(hass: HomeAssistant, sky, entry) -> None:
    """Without any feed at the start, Home Assistant tries again later."""
    sky.answer(FI_AREA, status=500)
    sky.answer(LOL, text="not json")
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_tracked_outside_the_circle(hass: HomeAssistant, sky, entry) -> None:
    """A tracked plane is followed when it leaves, with a trail."""
    sky.planes(plane("aaaaa1", 37.8, -122.42))
    coordinator = await set_up(hass, entry)
    await coordinator.async_track("aaaaa1", True)
    sky.planes()
    sky.answer(FI_ONE, json={"ac": [plane("aaaaa1", 39.0, -121.0)]})
    await update(hass, coordinator)
    [found] = coordinator.snapshot()["planes"]
    assert found["tracked"]
    assert found["trail"] == [[37.8, -122.42], [39.0, -121.0]]
    # It isn't counted as in range.
    assert hass.states.get("sensor.aerial_watch_aircraft_in_range").state == "0"

    sky.answer(FI_ONE, json={"ac": []})
    await update(hass, coordinator)
    assert coordinator.snapshot()["lost"] == [{"hex": "aaaaa1", "name": "TST1"}]
    asked = len(sky.asked(FI_ONE))
    await update(hass, coordinator)
    assert len(sky.asked(FI_ONE)) == asked  # not again right away

    await coordinator.async_track("aaaaa1", False)
    assert coordinator.snapshot()["lost"] == []


async def test_tracking_limit(hass: HomeAssistant, sky, entry) -> None:
    """Every tracked plane costs a request, so there's a limit."""
    coordinator = await set_up(hass, entry)
    for i in range(5):
        await coordinator.async_track(f"aaaaa{i}", True)
    with pytest.raises(TooManyTracked):
        await coordinator.async_track("bbbbb1", True)


async def test_settings_survive_a_restart(hass: HomeAssistant, sky, entry) -> None:
    """The radius and the tracked planes are remembered."""
    coordinator = await set_up(hass, entry)
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.aerial_watch_radius", "value": 60},
        blocking=True,
    )
    await coordinator.async_track("aaaaa1", True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "/dist/54" in sky.asked(FI_AREA)[-1]
    assert await hass.config_entries.async_unload(entry.entry_id)
    coordinator = await set_up(hass, entry)
    assert coordinator.radius == 60
    assert coordinator.tracked == {"aaaaa1": "AAAAA1"}
    assert hass.states.get("number.aerial_watch_radius").state == "60"


async def test_details_are_asked_once(hass: HomeAssistant, sky, entry) -> None:
    """Details and routes are saved, also over a restart."""
    sky.planes(plane("aaaaa1", 37.8, -122.0, flight="UAL123"))
    sky.answer(ROUTES, json=ROUTE)
    sky.answer(AIRCRAFT, json=DETAILS)
    coordinator = await set_up(hass, entry)
    route = coordinator.snapshot()["planes"][0]["route"]
    assert [stop["code"] for stop in route] == ["SFO", "DEN"]
    details = await coordinator.async_details("aaaaa1")
    assert details["type"] == "Boeing 737-800"
    assert details["photo"] == "https://photos.example/1.jpg"
    assert details["thumbnail"] == ""  # only https addresses

    assert await hass.config_entries.async_unload(entry.entry_id)
    coordinator = await set_up(hass, entry)
    assert await coordinator.async_details("aaaaa1") == details
    assert coordinator.snapshot()["planes"][0]["route"] == route
    assert len(sky.asked(ROUTES)) == 1
    assert len(sky.asked(AIRCRAFT)) == 1


async def test_list_for_automations(hass: HomeAssistant, sky, entry) -> None:
    """The sensor lists what's in the circle, closest first."""
    sky.planes(
        plane("aaaaa2", 37.9, -122.0, flight="SWA123", t="B738", ownOp="BANK"),
        plane("aaaaa1", 37.8, -122.42, flight="N628TS", squawk="7700"),
        plane("aaaaa3", 38.9, -122.42),
    )
    sky.answer(ROUTES, json=ROUTE)
    sky.answer(AIRCRAFT, json=DETAILS)
    sky.answer(
        r"adsbdb\.com/v0/airline/SWA",
        json={"response": [{"name": "Southwest Airlines", "icao": "SWA"}]},
    )
    coordinator = await set_up(hass, entry)
    await update(hass, coordinator)
    assert len(sky.asked("/airline/")) == 1
    first, second = hass.states.get(COUNT).attributes["aircraft"]
    assert first["operator"] == "Test Air"
    assert second["operator"] == "Southwest Airlines"
    assert (first["name"], first["from"], first["to"]) == ("N628TS", None, None)
    assert first["emergency"] == "Emergency"
    assert (second["name"], second["from"], second["to"]) == ("SWA123", "SFO", "DEN")
    assert second["type_code"] == "B738"


async def test_saved_answers_get_old(
    hass: HomeAssistant, sky, entry, freezer: Any
) -> None:
    """Old answers are asked again, and kept if that fails."""
    library = (await set_up(hass, entry)).library
    sky.answer(AIRCRAFT, json=DETAILS)
    details = await library.async_plane("aaaaa1")
    freezer.tick(29 * 86400)
    await library.async_plane("aaaaa1")
    assert len(sky.asked(AIRCRAFT)) == 1
    freezer.tick(2 * 86400)
    sky.answer(AIRCRAFT, status=500)
    assert await library.async_plane("aaaaa1") == details
    assert len(sky.asked(AIRCRAFT)) == 2


async def test_unknown_planes_are_saved_for_a_day(
    hass: HomeAssistant, sky, entry, freezer: Any
) -> None:
    """A plane without details isn't asked about at every tap."""
    library = (await set_up(hass, entry)).library
    assert await library.async_plane("aaaaa1") is None
    assert await library.async_plane("aaaaa1") is None
    assert len(sky.asked(AIRCRAFT)) == 1
    freezer.tick(86401)
    await library.async_plane("aaaaa1")
    assert len(sky.asked(AIRCRAFT)) == 2


async def test_library_has_a_limit(hass: HomeAssistant, sky, entry) -> None:
    """The ones not used for longest go first."""
    library = (await set_up(hass, entry)).library
    with patch("custom_components.aerial_watch.library.MAX_SAVED", 2):
        for code in ("aaaaa1", "aaaaa2", "aaaaa1", "aaaaa3", "aaaaa1"):
            await library.async_plane(code)
    assert len(sky.asked(AIRCRAFT)) == 3


async def test_private_flights_have_no_route_lookup(
    hass: HomeAssistant, sky, entry
) -> None:
    """A registration as the flight isn't an airline flight."""
    sky.planes(plane("aaaaa1", 37.8, -122.42, flight="N628TS"))
    await set_up(hass, entry)
    assert not sky.asked(ROUTES)


async def test_background_updates(
    hass: HomeAssistant, sky, entry, freezer: Any
) -> None:
    """Off means nothing is asked until a card opens."""

    async def wait(minutes: int) -> int:
        before = len(sky.asked(FI_AREA))
        for _ in range(minutes * 4):
            freezer.tick(15)
            async_fire_time_changed(hass)
            await hass.async_block_till_done(wait_background_tasks=True)
        return len(sky.asked(FI_AREA)) - before

    async def choose(option: str) -> None:
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": SELECT, "option": option},
            blocking=True,
        )
        await wait(1)

    coordinator = await set_up(hass, entry)
    assert hass.states.get(SELECT).state == "1_min"
    assert 8 <= await wait(10) <= 10

    await choose("5_min")
    assert await wait(20) in (3, 4)

    await choose("off")
    await wait(5)
    assert await wait(60) == 0
    assert hass.states.get(COUNT).state == "unavailable"

    stop = coordinator.async_watch()
    assert await wait(5) >= 15
    assert hass.states.get(COUNT).state == "0"
    stop()
    await wait(1)
    assert await wait(60) == 0
    assert hass.states.get(COUNT).state == "unavailable"

    # It's remembered, and can be turned on again without opening a card.
    assert await hass.config_entries.async_unload(entry.entry_id)
    await set_up(hass, entry)
    assert hass.states.get(SELECT).state == "off"
    await choose("1_min")
    assert await wait(10) >= 8


@pytest.mark.parametrize(
    ("category", "kind"),
    [("A3", "plane"), ("A7", "helicopter"), ("B1", "glider"), (None, "plane")],
)
async def test_kinds(
    hass: HomeAssistant, sky, entry, category: str | None, kind: str
) -> None:
    """It's not just planes."""
    sky.planes(plane("aaaaa1", 37.8, -122.42, category=category))
    coordinator = await set_up(hass, entry)
    assert coordinator.data[0]["kind"] == kind


def test_pick_leg() -> None:
    """The direction decides between there and back, and wrong routes are hidden."""
    stops = [SFO, DEN, SFO]
    assert pick_leg(stops, 38.8, -114.0, 80) == [SFO, DEN]
    assert pick_leg(stops, 38.8, -114.0, 260) == [DEN, SFO]
    assert pick_leg(stops, 47.6, -122.3, 0) is None


async def test_websocket(hass: HomeAssistant, sky, entry, hass_ws_client) -> None:
    """The card gets planes, and changes things."""
    sky.planes(plane("aaaaa1", 37.8, -122.42))
    coordinator = await set_up(hass, entry)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
    assert (await client.receive_json())["success"]
    snap = (await client.receive_json())["event"]
    assert snap["radius"] == 25
    assert snap["planes"][0]["hex"] == "aaaaa1"
    assert coordinator.update_interval == WATCHED_INTERVAL
    await client.close()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert coordinator.update_interval == timedelta(minutes=1)

    client = await hass_ws_client(hass)
    for message, works in (
        ({"type": f"{DOMAIN}/radius", "miles": 40}, True),
        ({"type": f"{DOMAIN}/radius", "miles": 4000}, False),
        ({"type": f"{DOMAIN}/background", "minutes": 5}, True),
        ({"type": f"{DOMAIN}/background", "minutes": 2}, False),
        ({"type": f"{DOMAIN}/track", "hex": "aaaaa1", "track": True}, True),
        ({"type": f"{DOMAIN}/track", "hex": "../../x", "track": True}, False),
        ({"type": f"{DOMAIN}/details", "hex": "aaaaa1"}, True),
    ):
        await client.send_json_auto_id(message)
        assert (await client.receive_json())["success"] is works
    assert coordinator.radius == 40
    assert coordinator.background == 5
    assert "aaaaa1" in coordinator.tracked

    await hass.config_entries.async_unload(entry.entry_id)
    await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
    assert (await client.receive_json())["error"]["code"] == "not_found"


async def test_setup_and_remove(hass: HomeAssistant, sky, hass_storage) -> None:
    """Setting up takes one click, and removing cleans up."""
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert flow["type"] is FlowResultType.FORM
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert done["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    await done["result"].runtime_data.async_set_radius(10)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert f"{DOMAIN}.settings" in hass_storage
    await hass.config_entries.async_remove(done["result"].entry_id)
    assert not [key for key in hass_storage if key.startswith(DOMAIN)]
