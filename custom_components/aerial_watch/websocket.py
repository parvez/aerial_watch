"""What the card asks Home Assistant for."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.websocket_api import ActiveConnection
from homeassistant.core import HomeAssistant, callback

from .const import BACKGROUND_CHOICES, DOMAIN, MAX_RADIUS, MAX_TRACKED, MIN_RADIUS
from .coordinator import PlanesCoordinator, TooManyTracked

CODE = vol.All(str, vol.Lower, vol.Match(r"^[0-9a-f]{6}$"))


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    """Register the commands."""
    for command in (ws_subscribe, ws_radius, ws_background, ws_track, ws_details):
        websocket_api.async_register_command(hass, command)


@callback
def _coordinator(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> PlanesCoordinator | None:
    if entries := hass.config_entries.async_loaded_entries(DOMAIN):
        return entries[0].runtime_data
    connection.send_error(
        msg["id"], websocket_api.ERR_NOT_FOUND, "Aerial Watch isn't running"
    )
    return None


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send the planes now and after every change."""
    if not (coordinator := _coordinator(hass, connection, msg)):
        return

    @callback
    def send() -> None:
        connection.send_message(
            websocket_api.event_message(msg["id"], coordinator.snapshot())
        )

    stop_listening = coordinator.async_add_listener(send)
    stop_watching = coordinator.async_watch()

    @callback
    def stop() -> None:
        stop_listening()
        stop_watching()

    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])
    send()


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/radius",
        vol.Required("miles"): vol.All(
            vol.Coerce(float), vol.Range(min=MIN_RADIUS, max=MAX_RADIUS)
        ),
    }
)
@websocket_api.async_response
async def ws_radius(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change the radius."""
    if coordinator := _coordinator(hass, connection, msg):
        await coordinator.async_set_radius(msg["miles"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/background",
        vol.Required("minutes"): vol.All(int, vol.In(BACKGROUND_CHOICES)),
    }
)
@websocket_api.async_response
async def ws_background(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change how often planes are read while no card is open."""
    if coordinator := _coordinator(hass, connection, msg):
        await coordinator.async_set_background(msg["minutes"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/track",
        vol.Required("hex"): CODE,
        vol.Required("track"): bool,
    }
)
@websocket_api.async_response
async def ws_track(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Start or stop tracking a plane."""
    if not (coordinator := _coordinator(hass, connection, msg)):
        return
    try:
        await coordinator.async_track(msg["hex"], msg["track"])
    except TooManyTracked:
        connection.send_error(
            msg["id"],
            "too_many",
            f"You can track {MAX_TRACKED} aircraft. Stop tracking one first.",
        )
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/details", vol.Required("hex"): CODE}
)
@websocket_api.async_response
async def ws_details(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send a plane's owner, type and photo."""
    if coordinator := _coordinator(hass, connection, msg):
        connection.send_result(msg["id"], await coordinator.async_details(msg["hex"]))
