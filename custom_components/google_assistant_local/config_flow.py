"""Config flow for Google Assistant Local."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_PORT
from homeassistant.core import callback

from .const import DEFAULT_PORT, DOMAIN


def _build_schema(port: int) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_PORT, default=port): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=65535)
            ),
        }
    )


class GoogleAssistantLocalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Google Assistant Local."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        if user_input is not None:
            port = int(user_input[CONF_PORT])
            return self.async_create_entry(
                title=f"Google Assistant Local (:{port})",
                data={CONF_PORT: port},
            )

        return self.async_show_form(
            step_id="user",
            data_schema=_build_schema(DEFAULT_PORT),
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> GoogleAssistantLocalOptionsFlow:
        """Get the options flow for this handler."""
        return GoogleAssistantLocalOptionsFlow()


class GoogleAssistantLocalOptionsFlow(OptionsFlowWithReload):
    """Handle options flow for Google Assistant Local."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_PORT: int(user_input[CONF_PORT])},
            )

        current_port = int(
            self.config_entry.options.get(
                CONF_PORT, self.config_entry.data.get(CONF_PORT, DEFAULT_PORT)
            )
        )
        return self.async_show_form(
            step_id="init",
            data_schema=_build_schema(current_port),
        )
