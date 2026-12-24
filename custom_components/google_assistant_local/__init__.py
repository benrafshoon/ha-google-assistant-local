"""Local plain-HTTP webhook server for Google Assistant local fulfillment."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from http import HTTPStatus
from ipaddress import IPv6Address, ip_address, ip_network
import logging
from pathlib import Path
from typing import Any

from aiohttp import web
import ifaddr

from homeassistant.components.google_assistant import smart_home
from homeassistant.components.google_assistant.const import (
    DOMAIN as GOOGLE_ASSISTANT_DOMAIN,
    SOURCE_LOCAL,
)
from homeassistant.components.google_assistant.helpers import (
    AbstractConfig,
    GoogleEntity,
)
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_PORT, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.util import network as network_util
from homeassistant.util.dt import utcnow

from .const import DEFAULT_PORT

_LOGGER = logging.getLogger(__name__)

_LOCAL_HOME_DIR = Path(__file__).parent / "local_home"
_STATIC_ASSET_TYPES: dict[str, str] = {
    "index.html": "text/html",
    "app.js": "application/javascript",
}

type GoogleAssistantLocalConfigEntry = ConfigEntry[GoogleAssistantLocalServer]


def _is_local_request(request: web.Request) -> bool:
    """Return True if the request originates from a local network address."""
    remote = request.remote
    if not remote:
        return False
    try:
        addr = ip_address(remote)
        if isinstance(addr, IPv6Address) and addr.ipv4_mapped is not None:
            addr = addr.ipv4_mapped
    except ValueError:
        _LOGGER.debug("Unable to parse remote IP %s", remote)
        return False
    if network_util.is_local(addr):
        return True
    # Allow global unicast IPv6 peers on a directly connected host prefix
    # (network_util.is_local only matches RFC 6890 loopback/private/link-local).
    return isinstance(addr, IPv6Address) and any(
        addr in ip_network(f"{ip.ip[0]}/{ip.network_prefix}", strict=False)
        for adapter in ifaddr.get_adapters()
        for ip in adapter.ips
        if ip.is_IPv6 and isinstance(ip.ip, tuple) and ip.network_prefix > 0
    )


def _load_static_assets() -> dict[str, tuple[str, str]]:
    """Read local-home static assets from disk."""
    return {
        name: ((_LOCAL_HOME_DIR / name).read_text(encoding="utf-8"), content_type)
        for name, content_type in _STATIC_ASSET_TYPES.items()
    }


class GoogleAssistantLocalServer:
    """Plain-HTTP LAN webhook listener that dispatches to core google_assistant."""

    def __init__(self, hass: HomeAssistant, port: int) -> None:
        """Initialize the server wrapper."""
        self.hass = hass
        self.port = port
        self._runner: web.AppRunner | None = None
        self._orig_sync_serialize: Callable[..., dict[str, Any]] | None = None
        self._static_assets: dict[str, tuple[str, str]] = {}
        self.last_local_request: datetime | None = None
        self.request_count: int = 0

    async def async_start(self) -> None:
        """Start the plain-HTTP webhook server and wrap sync_serialize."""
        self._static_assets = await self.hass.async_add_executor_job(
            _load_static_assets
        )

        app = web.Application()
        app.router.add_post("/api/webhook/{webhook_id}", self._handle_webhook)
        app.router.add_get("/local-home/{asset}", self._handle_static)

        runner = web.AppRunner(app)
        await runner.setup()
        try:
            site = web.TCPSite(runner, port=self.port)
            await site.start()
        except OSError:
            await runner.cleanup()
            raise

        self._runner = runner
        self._install_sync_wrapper()
        _LOGGER.info("Started Google Assistant Local HTTP server on port %d", self.port)

    async def async_stop(self, _event: Event | None = None) -> None:
        """Restore sync_serialize and stop the HTTP server."""
        if self._orig_sync_serialize is not None:
            GoogleEntity.sync_serialize = self._orig_sync_serialize  # type: ignore[method-assign]
            self._orig_sync_serialize = None

        if self._runner is not None:
            runner = self._runner
            self._runner = None
            await runner.cleanup()
            _LOGGER.info("Stopped Google Assistant Local HTTP server")

    def _install_sync_wrapper(self) -> None:
        """Wrap GoogleEntity.sync_serialize to attach local SDK customData."""
        orig = GoogleEntity.sync_serialize
        self._orig_sync_serialize = orig
        server = self

        def _patched_sync_serialize(
            entity: GoogleEntity, agent_user_id: str, instance_uuid: str
        ) -> dict[str, Any]:
            device = orig(entity, agent_user_id, instance_uuid)
            if (
                "customData" not in device
                and entity.should_expose_local()
                and (webhook_id := entity.config.get_local_webhook_id(agent_user_id))
            ):
                device["otherDeviceIds"] = [{"deviceId": entity.entity_id}]
                device["customData"] = {
                    "webhookId": webhook_id,
                    "httpPort": server.port,
                    "uuid": instance_uuid,
                }
            return device

        GoogleEntity.sync_serialize = _patched_sync_serialize  # type: ignore[method-assign]

    def _get_google_config(self) -> AbstractConfig | None:
        """Return the active core GoogleConfig from the loaded google_assistant entry."""
        for entry in self.hass.config_entries.async_entries(GOOGLE_ASSISTANT_DOMAIN):
            if entry.state is ConfigEntryState.LOADED and entry.runtime_data is not None:
                return entry.runtime_data
        return None

    async def _handle_static(self, request: web.Request) -> web.Response:
        """Serve local-home static files (index.html, app.js) to LAN clients."""
        if not _is_local_request(request):
            return web.Response(status=HTTPStatus.FORBIDDEN)
        name = request.match_info["asset"]
        asset = self._static_assets.get(name)
        if asset is None:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        text, content_type = asset
        _LOGGER.debug("Served /local-home/%s to %s", name, request.remote)
        return web.Response(
            text=text,
            content_type=content_type,
            charset="utf-8",
            headers={"Cache-Control": "no-cache"},
        )

    async def _handle_webhook(self, request: web.Request) -> web.Response:
        """Handle incoming local fulfillment POST /api/webhook/{webhook_id}."""
        if not _is_local_request(request):
            _LOGGER.warning(
                "Rejected non-local Google Assistant webhook request from %s",
                request.remote,
            )
            return web.Response(status=HTTPStatus.OK)

        google_config = self._get_google_config()
        if google_config is None:
            _LOGGER.debug("google_assistant entry is not loaded; ignoring webhook")
            return web.Response(status=HTTPStatus.OK)

        webhook_id = request.match_info["webhook_id"]
        agent_user_id = google_config.get_agent_user_id_from_webhook(webhook_id)
        if agent_user_id is None:
            _LOGGER.debug("Received unknown webhook request from %s", request.remote)
            return web.Response(status=HTTPStatus.OK)

        try:
            payload = await request.json()
        except ValueError:
            return web.Response(status=HTTPStatus.BAD_REQUEST)

        self.last_local_request = utcnow()
        self.request_count += 1

        if _LOGGER.isEnabledFor(logging.DEBUG):
            msgid = (
                payload.get("requestId", "<UNKNOWN>")
                if isinstance(payload, dict)
                else "<UNKNOWN>"
            )
            _LOGGER.debug(
                "Received local message %s from %s (JS %s)",
                msgid,
                request.remote,
                request.headers.get("HA-Cloud-Version", "unknown"),
            )

        if not google_config.enabled:
            return web.json_response(
                smart_home.api_disabled_response(payload, agent_user_id)
            )

        result = await smart_home.async_handle_message(
            self.hass,
            google_config,
            agent_user_id,
            google_config.get_local_user_id(webhook_id),
            payload,
            SOURCE_LOCAL,
        )
        return web.json_response(result)


async def async_setup_entry(
    hass: HomeAssistant, entry: GoogleAssistantLocalConfigEntry
) -> bool:
    """Set up Google Assistant Local from a config entry."""
    port = int(entry.options.get(CONF_PORT, entry.data.get(CONF_PORT, DEFAULT_PORT)))

    server = GoogleAssistantLocalServer(hass, port=port)
    try:
        await server.async_start()
    except OSError as err:
        raise ConfigEntryNotReady(
            f"Unable to bind Google Assistant Local HTTP server on port {port}: {err}"
        ) from err

    expected_title = f"Google Assistant Local (:{port})"
    if entry.title != expected_title:
        hass.config_entries.async_update_entry(entry, title=expected_title)

    entry.runtime_data = server
    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, server.async_stop)
    )
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: GoogleAssistantLocalConfigEntry
) -> bool:
    """Unload a config entry."""
    await entry.runtime_data.async_stop()
    return True
