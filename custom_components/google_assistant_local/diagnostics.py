"""Diagnostics support for Google Assistant Local."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import GoogleAssistantLocalConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: GoogleAssistantLocalConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    server = entry.runtime_data
    return {
        "port": server.port,
        "request_count": server.request_count,
        "last_local_request": (
            server.last_local_request.isoformat()
            if server.last_local_request is not None
            else None
        ),
    }
