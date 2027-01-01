# Guest portal from a fresh source checkout

The basic independent enrollment/media profile in [SETUP.md](../SETUP.md) does not install the full existing guest relay or intercom. A home with its own configured paired relay and owner publisher can build the checked-in guest client from public source, without an operator's previous deployment assets. The guest portal uses the existing signed guest challenge, owner authorization and encrypted real-read broker. This path is not the installation-specific 248–252 overlay or a complete production intercom provisioning procedure.

## Build public assets

From the checkout, with Node 24, create a new directory outside the maintained source:

```sh
node tools/guest-ui.mjs --portable ../guest-public 2027.01.01.1
```

The portable build includes the checked-in signed guest client, shared theme/brand, current vendored visual dependencies, room renderer, icons, and font. It writes a `guest-static.json` with hashes for exactly thirteen assets. The original signed client code remains unchanged. The separate existing-home overlay modes of `tools/guest-ui.mjs` still require the operator's own reviewed prior guest build. They are neither a fresh-install prerequisite nor a guarantee that the portable guest matches every later deployed guest UI feature.

## Bind the existing guest service

Use the home's existing authenticated paired relay database and desktop descriptor, not an enrollment test identity or an example credential. The existing owner publisher must already serve the intended home, process the broker's `owner-read-poll` and `owner-read-complete` operations, and provide the requested real map/camera/kiosk resources. Identify and verify those resources first. Keep the actual capability registry and database outside source.

Create an external private folder for guest state and a JSON array of the exact real read capabilities the installed owner publisher actually supports. Each record has `op`, `resource`, and `label`. The admitted read ops are `map.live.read`, `camera.live.read`, and `kiosk.live.read`. For example, the following IDs are placeholders that must be replaced with the installed operator's verified resources:

```json
[
  {"op":"map.live.read","resource":"example-room","label":"Room"},
  {"op":"camera.live.read","resource":"example-camera","label":"Camera"}
]
```

Use the normal OS-managed service on the intended host, with the following **private** environment values. Do not place owner tokens, descriptors, databases or these installation-specific values in the repository:

| Environment key | Meaning |
|---|---|
| `GUEST_ORIGIN` | The home's configured exact HTTPS origin, without trailing slash. |
| `GUEST_PORT` | The chosen local guest service port (the existing default is 3878). |
| `GUEST_STATE` | External private guest database directory, created by the installer. |
| `PAIR_DB` | Existing paired relay database. |
| `PAIR_DESCRIPTOR` | Existing private desktop descriptor, containing the established owner authentication hash. |
| `GUEST_CAPABILITIES_FILE` | External JSON file with the exact supported real read capability records above. |
| `GUEST_PUBLIC_DIR` | Absolute external directory produced by the portable guest source build. |

Run the existing server entrypoint `node modules/guest/owner-release/server/fixture-server.mjs` with these values. Its legacy filename reflects the earlier implementation; the configured real-read paths use the same owner gate and signed grants. It listens on loopback, checks the supplied asset hashes, and admits only its existing guest routes and declared static assets. No private source overlay, actual home's data or live capture is supplied by this source build. The legacy demo fixture paths are not the normal real read interface and must not be mistaken for actual home reads.

Configure the home's own HTTPS reverse proxy to route `/housebot/guest/` and `/v1/housebot-guest/` to this local service under the same origin as the owner's publisher. The guest client additionally uses `/icons.svg`, `/noto-sans-mono.ttf`, `/housebot/room-viewer.mjs`, and the declared `/housebot/vendor/` assets. The portable output includes those exact dependencies; serve their explicit paths from the guest service or the equivalent reviewed hub assets. Do not expose loopback backend ports externally.

Verify the static guest page and actual owner-authenticated preset inventory before issuing an invitation. A real read requires the already-configured paired publisher and the guest's own signed grant and recipient encryption key. No capability should be advertised merely because this server starts. Existing media and intercom policies are independent; this portable guest configuration provides the original real-read path, not a new live calling, recording, playback, or control provider.

## Reproduce the clean neutral test

```sh
node tests/portable-guest.mjs
node --test modules/guest/owner-release/tests/test-owner-invite.mjs
```

The first check builds all thirteen assets from source, verifies served bytes and owner gate using newly generated temporary credentials/database, confirms the configured read capabilities, rejects an unauthorized owner/origin and nonexistent grant, and verifies zero invitations or guest grants were created. The second uses only disposable in-memory fixture grants to test existing signed authorization, expiry and revocation. Neither connects to a real house, opens a call, or discloses media. An independent operator still must qualify their actual paired publisher, TLS, read availability and physical guest behavior before inviting another person.
