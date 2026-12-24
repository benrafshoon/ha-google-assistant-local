# Google Assistant Local for Home Assistant

A custom Home Assistant integration that enables Google Assistant Local Fulfillment (Local Home SDK) when Home Assistant terminates TLS directly (`ssl_certificate` / `ssl_key` configured on `http`), without requiring a reverse proxy or modifying Core files.

## Background

Google's Local Home SDK connects to Home Assistant by local IP over plain HTTP (`httpPort` from `SYNC` `customData`). Because of that constraint, Home Assistant's built-in `google_assistant` integration disables local fulfillment whenever `use_ssl` is enabled on HA's `http` server.

## How It Works

**Google Assistant Local** attaches to the loaded core `google_assistant` integration without duplicating its traits, entities, or state reporting:

- Starts a LAN-only plain-HTTP server on a dedicated port (default `8125`, bound on `0.0.0.0` and `[::]`).
- Accepts `POST /api/webhook/{webhook_id}` from local network peers (RFC 6890 loopback/private/link-local ranges plus directly connected host IPv6 prefixes) and dispatches incoming requests to `google_assistant.smart_home.async_handle_message(..., SOURCE_LOCAL)`.
- Wraps `GoogleEntity.sync_serialize` (restored on unload or shutdown) to attach `otherDeviceIds` and `customData` (`webhookId`, `httpPort`, `uuid`) to locally eligible entities during `SYNC`.
- Serves `/local-home/index.html` and `/local-home/app.js` to LAN clients for Google Home Developer Console **Testing URLs**, avoiding GCS HTTP `403` upload failures (`NabuCasa/home-assistant-google-assistant-local-sdk#39`) and including the Cast shell `3.80` `IDENTIFY` fix (`NabuCasa/home-assistant-google-assistant-local-sdk#41`).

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
2. Set the plain-HTTP listening port (default `8125`). You can change the port later from the integration's **Configure** button.
3. In the Google Home Developer Console under **Cloud-to-cloud → Local fulfillment**, set:
   - **Testing URL (Chrome):** `http://<HA_LAN_IP>:8125/local-home/index.html`
   - **Testing URL (Node):** `http://<HA_LAN_IP>:8125/local-home/app.js`
   - **mDNS scan config:** service name `.*._home-assistant._tcp.local`
4. Restart your Google Home / Nest speakers so they load the local fulfillment app and run `IDENTIFY` / `REACHABLE_DEVICES`.

## Diagnostics

Under **Settings → Devices & services → Google Assistant Local → ⋮ → Download diagnostics**, you can download a JSON snapshot containing `port`, `request_count`, and `last_local_request`.

## Upstream Attribution

`custom_components/google_assistant_local/local_home/app.js` is derived from [NabuCasa/home-assistant-google-assistant-local-sdk](https://github.com/NabuCasa/home-assistant-google-assistant-local-sdk) (Apache-2.0), patched with [PR #41](https://github.com/NabuCasa/home-assistant-google-assistant-local-sdk/pull/41) for Cast shell `3.80` compatibility.
