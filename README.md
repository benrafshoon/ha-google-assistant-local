# Google Assistant Local for Home Assistant

A custom Home Assistant integration that enables Google Assistant Local Fulfillment (Local Home SDK) when Home Assistant terminates TLS directly (`ssl_certificate` / `ssl_key` configured on `http`), without requiring a reverse proxy or modifying Core files.

## Problems Addressed

### 1. Core disables local fulfillment when HA terminates TLS

Google's Local Home SDK connects to Home Assistant by local IP over plain HTTP (`httpPort` from `SYNC` `customData`). In `@google/local-home-sdk`, `HttpOptions.isSecure` is `@hidden @deprecated`, `Constants.Protocol` only exposes `BLE`, `HTTP`, `TCP`, and `UDP`, and public CA certificates cannot validate RFC 1918 IP addresses. Home Assistant's built-in `google_assistant` integration mirrors this by disabling local fulfillment whenever `use_ssl` is enabled on HA's `http` server.

- **Upstream tracking:**
  - [OpenHomeFoundation/roadmap#47](https://github.com/OpenHomeFoundation/roadmap/issues/47) — *HTTP server configuration through the UI (removing port 8123)*
  - [home-assistant/epics#118](https://github.com/home-assistant/epics/issues/118) — *HTTP Server Configuration - Phase 2: SSL/TLS UI and Dual Stack*
- **Fix in this integration:** Runs a separate LAN-only plain-HTTP server on a dedicated port (default `8125`, bound on `0.0.0.0` and `[::]`), wraps `GoogleEntity.sync_serialize` (restored on unload or shutdown) to attach `otherDeviceIds` and `customData` (`webhookId`, `httpPort`, `uuid`) to locally eligible entities during `SYNC`, and dispatches `POST /api/webhook/{webhook_id}` directly to `homeassistant.components.google_assistant.smart_home.async_handle_message(..., SOURCE_LOCAL)`.

### 2. Google Home Developer Console uploaded `app.js` fails with HTTP `403 AccessDenied`

Uploading `app.js` in the Google Home Developer Console writes to a Google Cloud Storage bucket (`ndc-prod-<project>-public/TempFile_*.html`) that returns `403 AccessDenied` (`Anonymous caller does not have storage.objects.get access`) when Nest/Google Home devices attempt to load it.

- **Upstream bug reports:**
  - [NabuCasa/home-assistant-google-assistant-local-sdk#39](https://github.com/NabuCasa/home-assistant-google-assistant-local-sdk/issues/39) — *Using latest instructions and app.js works locally with debug but once uploaded never reaches home assistant instance*
  - [Google Issue Tracker #512514638](https://issuetracker.google.com/issues/512514638)
- **Fix in this integration:** Serves `/local-home/index.html` and `/local-home/app.js` directly from the local HTTP server (`Cache-Control: no-cache`, restricted to LAN peers) so Google Home Developer Console **Testing URLs** bypass Google's GCS hosting.

### 3. Cast shell `3.80+` breaks `IDENTIFY` in `app.js` `v2.1.6`

Google Home / Nest devices running Cast shell `3.80+` fail `IDENTIFY` with `DEVICE_NOT_FOUND` on released `v2.1.6` of Nabu Casa's `app.js`, leaving `EXECUTE` and `QUERY` intents stuck on `PARTNER_CLOUD`.

- **Upstream bug report & PR:**
  - [NabuCasa/home-assistant-google-assistant-local-sdk#40](https://github.com/NabuCasa/home-assistant-google-assistant-local-sdk/issues/40) — *Local Fulfillment app loads successfully but EXECUTE intents never reach Home Assistant (always falls back to PARTNER_CLOUD)*
  - [NabuCasa/home-assistant-google-assistant-local-sdk#41](https://github.com/NabuCasa/home-assistant-google-assistant-local-sdk/pull/41) — *Answer IDENTIFY on the device*
- **Fix in this integration:** Bundles `local_home/app.js` patched with PR `#41` (`v2.1.7`), which answers `IDENTIFY` on-device and removes `IDENTIFY` from the retry list. Note that after `IDENTIFY` and `REACHABLE_DEVICES` begin succeeding, Google's backend can still take ~60–90 minutes before routing `EXECUTE`/`QUERY` locally.

### 4. Core `network.is_local()` rejects LAN peers on global unicast IPv6 prefixes

Home Assistant Core's `webhook` (`local_only=True`) enforces LAN-only access with `homeassistant.util.network.is_local()`, which only matches static RFC 6890 loopback, private IPv4, ULA (`fc00::/7`), and link-local (`fe80::/10`) ranges. On dual-stack LANs with an ISP-delegated IPv6 prefix, HA advertises its global IPv6 address via mDNS; when a speaker connects from its global unicast IPv6 address on the same `/64` LAN, `is_local()` rejects the request.

- **Upstream bug report:**
  - [home-assistant/core#162384](https://github.com/home-assistant/core/issues/162384) — *HA does not correctly determine if an IPv6 address 'is local' (for example for a webhook trigger)*
- **Fix in this integration:** Extends `_is_local_request()` beyond `network.is_local()` to also accept `IPv6Address` peers belonging to any directly connected host IPv6 prefix (`ifaddr.get_adapters()` with `network_prefix > 0`), adapting automatically if the ISP rotates the delegated prefix.

## Requirements

- Home Assistant with the built-in **Google Assistant** (`google_assistant`) integration configured and linked.
- Google Home / Nest speakers on the same LAN as Home Assistant (with mDNS `_home-assistant._tcp.local` reachable).

## Installation

### HACS / Home Assistant Marketplace (Custom Repository)

1. Open **HACS** (or **Settings → Marketplace** on Home Assistant 2026.11+).
2. Open the menu and select **Custom repositories**.
3. Add `https://github.com/benrafshoon/ha-google-assistant-local` with category **Integration**.
4. Install **Google Assistant Local** and restart Home Assistant.

### Manual

1. Copy `custom_components/google_assistant_local` into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & services → Add integration** and search for **Google Assistant Local**.
2. Set the plain-HTTP listening port (default `8125`). The port can be changed later from the integration's **Configure** button.
3. In the Google Home Developer Console under **Cloud-to-cloud → Local fulfillment**, set:
   - **Testing URL (Chrome):** `http://<HA_LAN_IP>:8125/local-home/index.html`
   - **Testing URL (Node):** `http://<HA_LAN_IP>:8125/local-home/app.js`
   - **mDNS scan config:** service name `.*._home-assistant._tcp.local`
4. Restart your Google Home / Nest speakers so they load the local fulfillment app and run `IDENTIFY` / `REACHABLE_DEVICES`.

## Diagnostics

Under **Settings → Devices & services → Google Assistant Local → ⋮ → Download diagnostics**, you can download a JSON snapshot containing `port`, `request_count`, and `last_local_request`.

## Upstream Attribution

`custom_components/google_assistant_local/local_home/app.js` is derived from [NabuCasa/home-assistant-google-assistant-local-sdk](https://github.com/NabuCasa/home-assistant-google-assistant-local-sdk) (Apache-2.0), patched with [PR #41](https://github.com/NabuCasa/home-assistant-google-assistant-local-sdk/pull/41) for Cast shell `3.80` compatibility.
