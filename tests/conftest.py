"""Fixtures for Aerial Watch tests."""

from __future__ import annotations

from collections.abc import Generator
import re
from typing import Any
from unittest.mock import patch

import habluetooth.util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from homeassistant.core import HomeAssistant

from custom_components.aerial_watch.const import DOMAIN

# habluetooth 10 swapped recover_adapter for recover_adapter_with_result, but
# the test package still patches the old name, so every test errored.
if not hasattr(habluetooth.util, "recover_adapter"):
    habluetooth.util.recover_adapter = habluetooth.util.recover_adapter_with_result

HOME = (37.77123, -122.41987)


def plane(code: str, lat: float, lon: float, **more: Any) -> dict[str, Any]:
    """A plane the way the feeds send it."""
    return {
        "hex": code,
        "flight": "TST1    ",
        "r": "N1TEST",
        "desc": "BOEING 737-800",
        "alt_baro": 8000,
        "gs": 300.0,
        "track": 90.0,
        "seen_pos": 0.5,
        "lat": lat,
        "lon": lon,
    } | more


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from custom_components."""


@pytest.fixture(autouse=True)
def no_waiting() -> Generator[None]:
    """Don't wait a second between requests."""
    with patch("custom_components.aerial_watch.api.SPACING", 0):
        yield


class Sky:
    """The services, with answers that tests can change."""

    def __init__(self, mocker: AiohttpClientMocker) -> None:
        self.mocker = mocker
        self.answers: dict[str, dict[str, Any]] = {
            r"opendata\.adsb\.fi/api/v3/": {"json": {"ac": []}},
            r"opendata\.adsb\.fi/api/v2/hex/": {"json": {"ac": []}},
            r"api\.adsb\.lol/": {"json": {"ac": []}},
            r"vrs-standing-data\.adsb\.lol/": {"status": 404},
            r"api\.adsbdb\.com/": {"status": 404},
        }
        self._apply()

    def answer(self, part: str, **answer: Any) -> None:
        """Change what's answered for addresses with this part."""
        self.answers = {part: answer} | {
            k: v for k, v in self.answers.items() if k != part
        }
        self._apply()

    def planes(self, *planes: dict[str, Any]) -> None:
        """Put planes around home."""
        self.answer(r"opendata\.adsb\.fi/api/v3/", json={"ac": list(planes)})

    def _apply(self) -> None:
        calls = list(self.mocker.mock_calls)
        self.mocker.clear_requests()
        self.mocker.mock_calls.extend(calls)
        for part, answer in self.answers.items():
            self.mocker.get(re.compile(part), **answer)

    def asked(self, part: str) -> list[str]:
        """The addresses with this part that were read."""
        return [
            str(call[1])
            for call in self.mocker.mock_calls
            if re.search(part, str(call[1]))
        ]


@pytest.fixture
def sky(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> Sky:
    """Replace the services."""
    hass.config.latitude, hass.config.longitude = HOME
    return Sky(aioclient_mock)


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """An entry."""
    entry = MockConfigEntry(domain=DOMAIN, title="Aerial Watch")
    entry.add_to_hass(hass)
    return entry


async def set_up(hass: HomeAssistant, entry: MockConfigEntry) -> Any:
    """Set up the entry and return its coordinator."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry.runtime_data


async def update(hass: HomeAssistant, coordinator: Any) -> None:
    """Read the planes again."""
    await coordinator.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
