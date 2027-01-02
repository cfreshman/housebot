# Guest portal from a fresh source checkout

The basic independent enrollment/media profile in [SETUP.md](../SETUP.md) does not install the full existing guest relay or intercom. A home with its own configured paired relay and owner publisher can build the checked-in guest client from public source, without an operator's previous deployment assets. The guest portal uses the existing signed guest challenge, owner authorization and encrypted real-read broker. This path is not the installation-specific 248–252 overlay or a complete production intercom provisioning procedure.

## First remote relay release (new household)

This is the original relay/publisher path, not an extension of the portable enrollment account. Start with the [ordinary new-home checklist](../SETUP.md) and ask which features the owner actually needs. A household that only wants local enrollment, browser sensing and capture does not need the original relay. For remote guest access choose an always-on owner compute host, a persistent Linux HTTPS relay/reverse-proxy host (an existing host is fine), and a domain/subdomain the owner controls. Explain hosting/DNS cost and obtain consent before provisioning. Node and SQLite run on the relay; camera/room/intercom capabilities come from the home’s actual local providers, not the cloud server merely being online.

The existing **desktop pairing and signed receiver key storage currently uses Windows CurrentUser DPAPI**. There is no checked-in macOS Keychain or Linux Secret Service backend for this original desktop identity and signer. The portable enrollment/media profile works independently on compatible Windows, Linux and macOS, with its own private persisted identity. Do not substitute that identity, ephemeral test keys, another household’s descriptor, or unsigned receiver artifacts for a real original relay. A future platform adapter should use the native OS protected key store for the same desktop private key/token and Ed25519 signing-key contracts, with durable restart and signature verification tests; it is not implemented here.

On the intended owner Windows account, prepare a new private assembly using the documented `tools/assemble.py` instructions in [assembly and rollback](CUTOVER.md), selecting its real machine configuration and exact HTTPS origin. Keep the output outside the source checkout. Run the existing locked desktop dependencies from `turtle-hares/messages` (the original credential helper uses `web-push`); install the build dependencies in an approved isolated environment containing `messages/site/node_modules/esbuild`. The existing hub builder and relay package lock are used, not a new relay implementation. A minimal separate build dependency root may be prepared with `npm install --prefix <build-root>/messages/site --no-audit --no-fund esbuild@0.28.2` (in PowerShell use the actual absolute path). No package installation is performed automatically by the first-release helper.

From the public checkout, after verifying the private assembly and operator’s chosen origin:

```powershell
node tools/first-relay-release.mjs --assembly C:/private/housebot-first --origin https://home.example.org --dependency-root C:/private/housebot-build-deps
```

This one-time preparation uses the existing Windows credential bootstrap and existing Ed25519 signer, derives the initial release version from the original source stamps, builds and verifies the signed receiver, writes the public pairing descriptor and initial release files only into the selected private assembly, and invokes the original `hub/build.mjs`. It does not start a server. The generated release is under that assembly’s `turtle-hares/hub/dist/<version>`. Keep the signing/private identity keys in the original Windows account. The generated build contains the public descriptor and signed receiver, not those private keys. Never copy the descriptor or generated release from another household. Run this one-time helper on a new private assembly only; existing homes use [ordinary release updates](RELEASES.md). A failed preparation can be retried from a new verified assembly, retaining the intended newly generated Windows account identity rather than overwriting it.

With the owner’s approval, deploy that private release on the Linux relay host, install its exact `package-lock.json` via `npm ci`, and use the ordinary `node server-entry.mjs` with `TH_STATE` set to a dedicated writable data directory under `/var/lib/turtle-hares/` (required by the existing entrypoint) and optional `TH_PORT` for the local relay port (default 3877). Keep this directory persistent across upgrades. Set the same origin in the private deployment and the home’s owner publisher configuration. Use the chosen hostname’s trusted HTTPS reverse proxy for the entire relay, preserve the Origin header and WebSocket upgrade, and verify `/healthz`, `/housebot/` and `/connect/` through the public hostname before pairing. The home browser must independently approve the original normal phone pairing on the intended desktop; never reuse generated fixture identities. The guest routes are attached in the next sections.

The first-release neutral regression builds a real initial signed receiver, imports it on a clean runtime without executing any receiver operation, starts the original relay with temporary SQLite migrations, exercises ordinary generated phone pairing and restart durability, and binds the actual guest server to that same relay database and descriptor for a signed guest claim, an encrypted generated room map through the original read projection/broker, and revoke. The generated test does not provision a real host, open a camera or call, or prove a working physical publisher. The native home provider configuration, actual local/remote owner route, real map/camera/intercom availability, DNS, TLS, and device behavior remain operator acceptance checks. The private source assembly is not itself the running home.

## Edit existing invitation permissions

In the paired owner app, expand an existing individual invitation or public link and choose **Edit permissions**. Saving a new preset updates the guest linked to that individual invitation, or all existing and future guests of the public link. The original link, expiry, label, use count and recording preference are preserved. A guest still needs the normal accepted-call authority where required; editing a preset never accepts or starts a call.

## Feed announcements

An observer-authorized guest can send a virtual feeding. The paired owner publisher announces each newly accepted feed through the existing local TALK speaker path, using the host-assigned label and the durable feed UUID. The announcement uses the normal music ducking/restoration, not an agent conversation. It begins from the signed current feed cursor; existing historical items are not played, and exact request retries do not replay an announcement.

## Build public assets

From the checkout, with Node 24, create a new directory outside the maintained source:

```sh
node tools/guest-ui.mjs --portable ../guest-public 2027.01.01.1
```

The portable build includes the checked-in signed guest client, shared theme/brand, current vendored visual dependencies, room renderer, icons, and font. It writes a `guest-static.json` with hashes for exactly thirteen assets. The original signed client code remains unchanged. The separate existing-home overlay modes of `tools/guest-ui.mjs` still require the operator's own reviewed prior guest build. They are neither a fresh-install prerequisite nor a guarantee that the portable guest matches every later deployed guest UI feature.

## Bind the existing guest service

Use the home's existing authenticated paired relay database and desktop descriptor, not an enrollment test identity or an example credential. The existing owner publisher must already serve the intended home, process the broker's `owner-read-poll` and `owner-read-complete` operations, and provide the requested real map/camera/kiosk resources. Identify and verify those resources first. Keep the actual capability registry and database outside source.

Create an external private folder for guest state and a JSON array of the exact real read capabilities the installed owner publisher actually supports. Each record has `op`, `resource`, and `label`. The admitted read ops are `map.live.read`, `camera.live.read`, and `kiosk.live.read`. For example, the existing map reader uses `home-room`; camera IDs must be the installed operator's verified source IDs:

```json
[
  {"op":"map.live.read","resource":"home-room","label":"Room"},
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
# Optional QA: set HOUSEBOT_BUILD_DEPENDENCIES to a root containing
# messages/site/node_modules with esbuild, ws and web-push.
node tests/first-relay-release.mjs
node --test modules/guest/owner-release/tests/test-owner-invite.mjs
```

The first check builds all thirteen assets from source, verifies served bytes and owner gate using newly generated temporary credentials/database, confirms the configured read capabilities, rejects an unauthorized owner/origin and nonexistent grant, and verifies zero invitations or guest grants were created. The second uses only disposable in-memory fixture grants to test existing signed authorization, expiry and revocation. Neither connects to a real house, opens a call, or discloses media. An independent operator still must qualify their actual paired publisher, TLS, read availability and physical guest behavior before inviting another person.


### Optional guest link social preview

The portable guest build does not infer a public domain or generate a social card by default. An operator may prepare a logo/wordmark card for a configured HTTPS guest origin without changing pairing or media routes:

```sh
node tools/guest-share-preview.mjs ../guest-public/housebot/guest/index.html ../guest-share-review https://home.example.invalid
```

The optional review directory contains the replacement `index.html`, a 1200 × 630 PNG under `housebot/`, and `share-preview.json` with exact preimage/output hashes and the configured URL. Publish just the PNG under the public static hub at that URL and replace the guest HTML through the existing reviewed static release procedure. Do not replace unrelated static files or the neutral portable manifest. Repeat using each explicitly configured origin and its own guest HTML when a deployment has multiple routes. Existing titles/descriptions and unrelated HTML are preserved, and no credentials, private invitation links, or home-specific imagery are required. Run `node --test tests/guest-share-preview.test.mjs` for neutral source and overlay checks.
