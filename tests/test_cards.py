"""Tests for loading the dashboard card."""

from __future__ import annotations

from http import HTTPStatus
from pathlib import Path
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.aerial_watch import cards
from custom_components.aerial_watch.const import DOMAIN

CARD_URL = f"{cards.URL}/{cards.CARD_FILE}"


async def test_card_is_served_and_loaded(
    hass: HomeAssistant, hass_client_no_auth
) -> None:
    """The card loads on every page."""
    hass.config.components.add("frontend")
    with patch("custom_components.aerial_watch.cards.add_extra_js_url") as add_url:
        assert await async_setup_component(hass, DOMAIN, {})
    assert add_url.call_args[0][1].startswith(f"{CARD_URL}?v=")
    response = await (await hass_client_no_auth()).get(CARD_URL)
    assert response.status == HTTPStatus.OK
    source = Path(cards.__file__).parent / "www" / cards.CARD_FILE
    assert await response.text() == source.read_text()


async def test_no_frontend(hass: HomeAssistant) -> None:
    """Without the frontend the integration still sets up."""
    with patch("custom_components.aerial_watch.cards.add_extra_js_url") as add_url:
        assert await async_setup_component(hass, DOMAIN, {})
    add_url.assert_not_called()


def test_cards_wait_for_home_assistant() -> None:
    """Elements made before Home Assistant has started are lost."""
    source = (Path(cards.__file__).parent / "www" / cards.CARD_FILE).read_text()
    wait = source.index('customElements.whenDefined("home-assistant")')
    assert wait < source.index("\nclass ")
    assert wait < source.index("customElements.define(")
