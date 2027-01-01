# Existing home · assembly, review and rollback

This is the migration path for a working installation. For an already migrated home, use [scoped deployment](SCOPED-RELEASE.md) and [release verification](RELEASES.md). The [new-home installer](../SETUP.md) is separate. **Keep the current installation serving the home.** A source build neither updates the active release nor transfers its credentials. No new server, hardware purchase or independent beta is required for this comparison.

## One checkout, two installation targets

The home and optional workspace share `packages/ui`, the enrollment broker, grant projection, browser device client and wire contracts. `apps/housebot`, `apps/device` and `apps/harness` are the new browser surfaces. `services` supplies provider adapters. `src/housebot`, `native` and `integrations` retain the reviewed core and hardware adapters. The minimal installer can omit the harness.

The full existing installation is also present as source in `modules`. It has additional original clients, capabilities, OS processes and deployment tools. Preserve these where the simplified standalone UI has no equivalent. The [component map](MIGRATION.md) explains each source family. The two historical installation names below are relative path contracts. They require no second checkout or independent public product.

| Source group under modules | Runtime responsibility |
|---|---|
| home, runtime, perception, sensors, world, mapping | Acquisition, clocks, camera registration, map processing, spatial queries, event and evidence handling |
| media, intercom, guest, owner | Original publishing, room access, microphone capture, playback reference, calling, guest lifecycle and owner wire |
| station, displays, client-home, client-harness, client-platform | Station views and service, kiosks, existing mobile clients and worker build inputs |
| relay, platform, desktop, harness, intelligence | Relay services and migrations, host configuration, desktop runner, control, agent work, knowledge and model adapters |
| adapters, native, control | Hardware-specific I/O, media timing, launchers, device actions and native audio paths |

[The layout index](../modules/layout.json) maps each reviewed H or T input to a single source file, original digest, optional template substitutions and observed entrypoint status. [Aliases](../modules/links.json) restore additional import locations from the same implementation. [Overlay imports](../modules/overlay-imports.json) route variant-specific relative imports to their reviewed targets. A file name containing “stage” can be an active provider. Do not replace one by age or suffix.

## Build a fresh, inert installation

Use the release's Node 24 and Python 3.12. Commands below run from the unified checkout. The first two comparisons require existing source checkouts. They read approved files and compare in memory. They do not save operator values. Skip the comparisons when verifying a standalone export without the originals.

```sh
python -B tools/compare-system.py --home ../housebot --platform ../turtle-hares
python -B tools/migrate.py compare --housebot ../housebot --turtle-hares ../turtle-hares
python -B tools/migrate.py verify
python -B tools/assemble.py inventory
python -B tools/assemble.py bindings
python -B tools/assemble.py build ../housebot-stage
python -B tools/assemble.py verify ../housebot-stage
python -B tools/validate-python.py ../housebot-stage
node --experimental-vm-modules tools/validate-bundle.mjs ../housebot-stage
node tests/staged-owners.mjs ../housebot-stage
```

Pick a new path for each build. The assembler writes `housebot/` and `turtle-hares/` under that path plus `assembly.json` with digests, aliases, asset hashes and unset bindings. Source templates are expanded, [the integration adapters](../tools/installation_layout.py) apply the deployment configuration, and [the client builder](../tools/installed-ui.mjs) installs the shared mark, original font, header, icons and manifests. Existing origins, routes, storage keys and app IDs remain in their own scopes. The assembly does not install vendor dependencies or start the launchers.

Read `python-validation.json` for imports using search paths and required environment packages. Read `validation.json` for external JS packages and any missing local files. Static resolution cannot prove dynamic import selection, DLL loading or OS permissions. Use the existing compatible dependency environments and lock files. The browser and worker check resolves esbuild from the site package directory or the absolute package directory named by `HOUSEBOT_BUILD_DEPENDENCIES`. Run `node tools/compile-installed.mjs ../housebot-stage`. It builds in memory and records `compile-check.json`. It does not generate a signed release or embed a paired descriptor.

## Installation values stay private

The neutral build is for inspection and tests. Do not start production services from a neutral build. The `bindings` command lists keys, kinds, placeholders and call sites. The owner’s agent should reconcile the selected modules with private installation settings, not ask the owner to re-enter pairing codes. To bind a private build use `python -B tools/assemble.py build ../private-stage --values /private/location/values.json` with an external JSON object mapping keys to string substitutions using the source's quoting convention. Keep such output private. Do not commit, share or place it under the checkout.

| Setting | Effect |
|---|---|
| HOUSEBOT_MACHINE_CONFIG | Absolute existing machine configuration. The generated fallback supplies assembly roots only. Review any paths in the existing configuration before enabling writers. |
| HOUSEBOT_CONTROLLER_PORT | One loopback port for the staged desktop server, controller, Station roster, health checks, links and control clients. Defaults to the configured controller port or 3210. |
| HOUSEBOT_EXISTING_ONLY=1 | The staged controller propagates a failed connection instead of starting an absent desktop service. Set this for installed read checks. |
| HOUSEBOT_BRIDGE_PACKAGE | Absolute package file for the installed bridge SDK dependency set. |
| HOUSEBOT_STATION_ORIGIN | Station loopback HTTP origin for the home provider and publisher. Preserve the active origin for comparison. |
| HOUSEBOT_RELAY_BASE, HOUSEBOT_RELAY_STATE, HOUSEBOT_RELAY_PORT | Relay deployment base, state beneath it and service port. Existing TH_STATE and TH_PORT compatibility remains. |

Use the original provisioning and signature checks for the desktop pairing descriptor, receiver packages, allowed origins, deployment profile and release identifiers. The two expected release inputs are `messages/site/worker/desktop.json` and the generated `hub/site/chat-bundle.mjs`. The guest test server's `real-read-capabilities.local.mjs` is an additional local input outside the active graph. Device identities, grants, private endpoints, accounts, certificates, audio cue banks, model weights, recordings, world state and databases stay with their operator. Never create initial-owner invitations on an existing installation.

## Rehearse the existing home

1. Compare the snapshot against the current checkouts. If a worker has advanced, review its diff, preserve its upstream owner and re-run the relevant fixture before selecting a release. The comparison command reports changed paths without modifying either source.
2. Use [the provider checks](PROVIDERS.md) with the existing authorized read interfaces. For matching room reads use `node tests/installed-parity.mjs --stage ../housebot-stage --reference ../housebot --station http://127.0.0.1:18773` with the actual Station origin. Both readers consume the same response. No raw camera or audio input is requested.
3. Set `HOUSEBOT_STAGE` to the absolute assembly path and configure the external browser, WebSocket and FFmpeg dependencies described in [verification](VERIFICATION.md). Run `node tests/providers.mjs --video`. Only the disposable encrypted publisher test may create calls or change state. Compare the normal controller's authorized roster and health metadata through the staged reader in existing-only mode. Do not start another sensor loop, model, scheduler, relay or writer.
4. Preserve the original phone profile, host grants and approval roles. Rehearse migration on generated records and compare identities, names, optional hints, known transforms, scopes and epochs. Leave the original clients available for any action with no verified replacement. A private installed profile and its capabilities cannot be inferred from a blank installation.

## Coordinated switch and return

Only at the agreed cutover, record the working versions, origins, browser scopes, service definitions, startup arguments, dependency environments and active owners. Retain consistent backups of private state including SQLite journals or a proper database backup, signed artifacts and the previous release. Confirm rollback with the operator before changing routing.

Switch a read-only consumer first. Compare the same source identities, map frame and freshness, grants, call state, roster and action receipts. For a writer, transfer ownership once during a coordinated pause. Preserve the native direct UDP tap and original observation clocks. Check for gaps, duplicate owners and changed permissions. Avoid simultaneous writers.

If a check differs, restore the previous route and release, restore the previous process owner and reconcile any writes before considering a matched state restore. Confirm the original phone session, sensor freshness, media and controller reads. Keep both previous repositories and the release history intact. Any public distribution or retirement is a separate decision.
