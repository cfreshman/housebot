# Verification and open work

These are isolated results. An authorized pass used read-only data from the running installation. No production deployment, camera activation, guest call, real board credential or model invocation was part of the tests. See [the provider acceptance matrix](PROVIDERS.md).

## Current release

Use [the client build and release instructions](RELEASES.md) and [scoped deployment commands](SCOPED-RELEASE.md). The installed migration verified 2,114 selected source mappings, including 46 observed entrypoints. The initial 2,256 paths included 21 native external references. Subsequent scoped changes have independent receipts. The original source comparison is distinct from verification of a new component revision.

Run the browser checks with the QA environment below and a prepared private site path. Use `node tests/window-contract.mjs <site>` for restoration, active taps, exact widths, and zero and 34px bottom insets. Use `node tests/deployed-components.mjs <site>` for isolated Settings and Calls behavior. The media layout check `node tests/media-layout.mjs <site>` uses the installation's public media assets at the designated APP_ORIGIN and the original inert layout mode. It must not be presented as live playback evidence.

A fresh installation and restart passed with the optional workspace removed. The Windows test suite passed 29 Node and five Python cases. Separate disposable lifecycle tests exercised a Windows junction, native provider binding, raw brokers, a Station viewer update, new Python files, new and existing CommonJS files, refusal to overwrite a concurrent edit, successful activation, rollback and failed-start recovery.

## Existing system

Follow [the staged build procedure](CUTOVER.md). The test harness uses two profiles. The first assembles existing services without launching them. The second serves the shared apps with generated accounts. To inspect original client branding on the staged HTML, run `node tests/installed-client.mjs ../housebot-stage` with the browser environment below. It loads local assets and suppresses legacy service startup.

## Reproduce

From this repository with Node 24 and Python 3.12 including SQLite, run the following. The default executable is python on Windows and python3 on Linux and macOS. Set PYTHON to override it. Use python3 in the direct Python examples on Linux.

```sh
node tools/doctor.mjs
node tools/test.mjs
node tests/clean-install.mjs
node tests/harness-install.mjs
python -B tools/migrate.py verify
python -B tools/migrate.py stage ../home-only-proof --home-only
```

In the new proof folder run `node tests/clean-install.mjs`. The proof export intentionally excludes both harness directories, the full QA suite and sample host dependencies. Use the full candidate for previews and development.

The Station camera pack regression uses generated native-aspect video only. Run `node tests/station-camera-packing.mjs` for the BRIC slicing and gravity contracts; run `node tests/station-camera-pack-ui.mjs` with the optional QA browser environment for decoded layout, missing-feed compaction, outer gutter and no intertile gap.

The Station direct-only pose and sampled-frame display contracts run with generated evidence in the ordinary test suite. Run `node tests/station-visible-frame-ui.mjs` for pixel-level source-edge checks through portrait/landscape, held-frame changes, and `node tests/station-date-comma-ui.mjs` for locale punctuation and header geometry. Run `node tests/station-stable-camera-ui.mjs` for stable stale/live/reload geometry and `node tests/station-header-ui.mjs` for the full-view gutter, radius and heading. Cursor and weather fixture runs during ordinary tests. These fixtures never open a physical camera.

For an independent first signed relay and guest check, configure `HOUSEBOT_BUILD_DEPENDENCIES` as documented in [guest setup](GUEST-SETUP.md) and run `node tests/first-relay-release.mjs`. The test uses generated in-memory fixture keys (not a production DPAPI substitute), a new signed receiver verified with the existing verifier, actual disposable paired relay SQLite, guest grant claim/revoke and the existing encrypted map projection using generated geometry. It also checks the bundled receiver imports independently and ordinary unbundled machine settings still use the original config loader. No real house, DNS, media, or credentials are used.

The separate reference project is not part of the Housebot client, agent tools, relay or installation mapping. The ordinary suite checks that its old dedicated interfaces are absent. Existing external project folders and databases are not Housebot setup or cleanup targets. Older integrated release source is available at its prior Git revision; the current source builds the separated product.

For UI checks install Playwright Core and Chromium in a separate QA environment or use existing tools. Set `PLAYWRIGHT_MODULE` to the Playwright Core module entry file and `CHROMIUM_PATH` to the executable. If Playwright Core resolves normally and knows its Chromium build, omit these. Set `SCREENSHOTS` to a separate review directory. Run `node tests/ui.mjs`, `node tests/media.mjs` and `node tests/review.mjs`. The first two assert behavior. The last captures fresh states for visual review. The optional native test `python -B tests/clock_replay.py` needs PyAV, NumPy and FFmpeg on the host. It uses generated input.

## Earlier standalone and migration checks

| Check | Observed result |
|---|---|
| Sources | 96 standalone mappings, 57 exact and 39 adapted. The full installation has 2,114 baseline source mappings and 142 aliases, plus subsequent additions. Both indices retain SHA-256 digests. |
| Staged comparison | 46 observed script entrypoints. Original and staged readers returned identical room, live, view and map projections from a single Station response including 3,000 sparse samples and four hosts. The relocated controller read 27 agent records and three receivers using the existing machine configuration in place. An earlier coordinator check reported online. On the subsequent comparison the original and staged desktop link probes both timed out at about 15 seconds. Availability at handoff is unconfirmed. |
| Source resolution | 1,184 JS and 707 Python paths parsed. No active local JS import was missing outside the two designated release inputs. The Python check traced 37 observed Python scripts into 323 modules. Package and relative imports resolved. Search-path matches and 23 environment-dependent names still require the installed environment. |
| Original providers | The five original guest authorization and expiry tests, receiver readiness check and paired sensor control check passed in isolation. Eight app and worker entry graphs compiled with the private desktop descriptor left external. The guest test server also expects a local read configuration. |
| Browser input and mapping | A generated microphone, file-backed Chromium camera, existing recorder, real CPU indexer and held-out localization passed. See [media setup and evidence](MEDIA.md). |
| Optional workspace | Seven storage tests cover agent tracks, board, table, projects, schedules, chat and isolated settings. A separate installation proof toggles the optional app without changing the generated registry bytes. The unchanged microphone and account could resume. Anonymous and sensor workspace access failed as expected. |
| Two owner browsers | Run `node tests/harness-ui.mjs` in the browser QA environment. Fresh homes included two generated owners per run. The UI rejected a stale task edit, searched the end of a 77 KB text file, sealed a project, restored a draft after restart and preserved dragged spatial coordinates. Both motion settings passed on phone and desktop. No live controller, guest or real agent participated. |
| Installed providers | The isolated owner UI rendered controller health, the Station outline and sparse samples, four camera records, four sensor hosts, real intercom readiness and 27 agents through the authenticated controller. Counts are observations from one installation. No private captures exported. |
| Provider transport | An ephemeral original WebSocket relay and original publisher drove the new UI with generated credentials and records. Shared inventory and map, sensor names, sampled JPEG and video, and one completed accept/end sequence passed. Four generated H.264 sessions decoded in Chromium and each closed on navigation. |
| Installed identity | Both manifests, touch icon, SVG, ICO sizes, font file and all declared PNG routes passed. The browser decoded the 1024 px PNG and verified the face colors and 172 px margin on four sides. Both 393 × 793 at 3× and 1440 × 960 passed with each motion preference. |
| Clean Linux environment | Ubuntu 24.04 under WSL on the development PC. Extracted the standalone release before the full installation import in a temporary Linux directory with an empty home, clean environment, Linux Node 24.19 and system Python 3.12.3, no node_modules, no inherited pairing or project environment. Full harness, home-only export, onboarding, restart and test suite passed. This remains distinct from a physical independent beta installation. |
| Terminal setup | The first owner QR had been affected by Windows character conversion. Restored the original UTF-8 half blocks and verified the rendered terminal grid decodes to the expected full link using jsQR. |
| Existing enrollment | Original 13-case compatibility fixture and legacy scope migration tests passed. The issuer, sensor-only role and primary peer retain separate meaning. |
| Shared onboarding | Four successful device/app combinations. A microphone-only node and a harness board host each joined through each surface with fresh clients. Both apps read the identical durable projection. Host setup used actual board invitation, claim and linked grant SQL against generated SQLite data. |
| Lifecycle | Owner change, bad origin, expired, non-owner, wrong role and competing approval retained their expected behavior. The first restart replay took the broker's full 8.3 s waiting interval. Checking the existing enrollment receipt on restart removed the delay and preserved a single device record. |
| Existing home rehearsal | Existing viewer grant, derived host ID, original name and location remained stable through profile projection and reload without another QR. The historical profile source is simulated. No owner data imported. |
| Clean home | Fresh private data directory, generated owner and device credentials, role separation, twelve generated microphone descriptors over two registration batches and durable restart. A new browser session also scanned a generated device QR from a canvas track through the real decoder and approved it. |
| UI | Chromium at 393 × 793 CSS pixels at 3× with touch and 1440 × 960 desktop. Both OS motion settings. Navigation, QR, approval, form edits, long labels, scroll, task creation, draft, zoom, layer and intercom control states exercised. Same 400 ms entry animation in both settings. Both apps report the same computed navigation and button colors. |
| Palette and geometry | The standalone provider projection distinguishes current and last-known cameras. The installed UI retains the actual Gaussian display and uses the shared three-color palette. The main Station surface was preserved. |
| Browser media | Existing sampled-camera code verified a generated JPEG digest, decoded 160 × 90 and closed. Three exact 1,024-frame stereo blocks at 48 kHz from the original worklet in an OfflineAudioContext. Browser request interception could not serve the worklet directly, so the fixture loads the unchanged source bytes as a module Blob. No physical audio output. |
| Core | Five Python tests cover observation identity, separate clocks, timing evidence, intercom packet provenance, motion invalidation and newest-only dispatch. Native generated replay delivered 60/60 distinct frames through FFmpeg and PyAV with unchanged evidence IDs, independent QPC and precise UTC witness, and null physical capture estimates. |
| Read and action contracts | Native graph projection retained an unresolved location, integer wire values remained exact, and a controller receipt alone could not establish a physical effect. Browser capture pause required an actual matching stopped receipt. |

## Remaining boundaries

The installed checks used existing local display, status and controller interfaces. No historical browser storage was transferred and no signed receiver was published. The actual installed write paths, relay bundle, guest media, task dispatch and service ownership transfer stay with the existing system until [coordinated handoff](CUTOVER.md). Keep the same credentials, private inputs and dependency environments. A compiled graph alone cannot verify the operational results of a live switch.

Independent DNS and TLS setup, physical phone qualification and hardware endurance are separate new-home work. The optional measured-room viewer needs approved Three.js and Spark versions and its provider. The optional ROS2 bridge requires its native runtime.
