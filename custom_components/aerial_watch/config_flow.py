"""Setting up Aerial Watch: there's nothing to fill in."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN


class AerialWatchConfigFlow(ConfigFlow, domain=DOMAIN):
    """Asks to confirm."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set up Aerial Watch."""
        if user_input is not None:
            return self.async_create_entry(title="Aerial Watch", data={})
        return self.async_show_form(step_id="user")
