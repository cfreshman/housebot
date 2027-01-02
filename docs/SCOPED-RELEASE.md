# Scoped Python and CommonJS releases

Run from the canonical housebot checkout on the Windows home host. The existing virtual environment supplies psutil. Edit the canonical file reported by `tools/component.py`. Leave original checkouts, native installations and the active assembly alone. The examples below assume the adjacent installation roots. Resolve actual paths on another host.

```powershell
$py = (Resolve-Path ../housebot/.venv/Scripts/python.exe).Path
$target = @('--home','../housebot','--stage','../housebot-local/current')
& $py -B tools/component.py prepare_mesh_composition.py --installed ../housebot-local/current
& $py -B tools/component-release.py preview prepare_mesh_composition.py @target
& $py -B tools/component-release.py plan prepare_mesh_composition.py @target
```

The plan returns an ID, the files that will actually change and any affected route receipt numbers. Use the same ID for every operation on that plan. Plans live in the operator's private `component-releases` directory beside the resolved assembly. Review the list against the requested change and run the component’s own tests before applying it. Preview and plan start no services and write no live code. If nothing changed the tool reports that directly.

```powershell
$id = '<ID returned by plan>'
& $py -B tools/component-release.py apply --id $id @target
& $py -B tools/component.py prepare_mesh_composition.py --installed ../housebot-local/current
& $py -B tools/assemble.py verify ../housebot-local/current
```

Use the path reported by `component.py` for the approved job. When a rollback is needed run the following command.

```powershell
& $py -B tools/component-release.py rollback --id $id @target
```

## Which service owns this code?

- **Mesh preparation or composition.** Select `prepare_mesh_composition.py` and/or `run_mesh_composition.py`. These are on-demand entrypoints. No resident worker needs a restart. Run the activated script under `housebot/research/khronos-native-code`. Continue to use the immutable original installation's `mesh-composition-provider.json` and `mesh-deps`. The installer does not run a scan, composition or GPU job.
- **Khronos temporal changes.** Select `run_job_change.py`, `prepare_native_job.py` or `native_change_candidate.py`. The first activation includes the three interdependent source files and the two path lookups in `current_mapping_pipeline.py`. It targets the existing `sfm_watch.py` route when that pipeline changes. The assembly's `research/khronos-native-provider` junction remains untouched. The executable, original provider descriptor and its digest check stay in place. The sibling `khronos-native-code` is an ordinary directory.
- **Pose worker.** `plan latest_common_pose_stream.py --wait 20 @target` locates its registered single owner. For an imported module supply `--owner latest_common_pose_stream.py`. Use `--wait 20` on apply and rollback as well to allow model initialization. Confirm the new frame receipt and monitor freshness. Do not start a parallel model.
- **Scan worker.** `plan native_absolute_pose.py --owner consume.py --owner sfm_watch.py @target` targets only those readers. Specify the actual consumer for other imported modules. A worker currently running a child reconstruction must finish that job before a handoff. If a name is ambiguous, use its exact H/ key or the original route receipt number. Receipt numbers are stable across restarts and are not current PIDs.

Only the reviewed changed modules are staged. The release records prior bytes, assembly and owner receipts. It checks source and destination hashes, refuses links as write destinations, stops only the chosen independent workers, atomically replaces individual files and verifies the resumed owners. If the worker fails at startup the tool restores prior code, assembly and worker ownership. Do not bypass an outstanding release, run an old plan after another activation or restore a whole earlier assembly over newer changes. A new source edit needs a new plan. OS-scheduled services and launchers with host-specific edits continue to use their own deployment adapter.

Run `& $py -B tests/component-release.py` to exercise a disposable Windows junction, on-demand release, worker activation, rollback and failed startup. This test uses a generated idle worker with no sensor or account.

## Adding modules and combining Python with CommonJS

Use `modules/additions.json` to map new runtime keys to canonical sources without modifying the frozen incumbent index. The two new room mapping files are already mapped. For a new T/ module, add a mapping such as `"T/HousebotConversation/example.cjs":"modules/intelligence/example.cjs"` only when the source exists. Existing T/ components use the original index. The plan records a missing preimage for a new destination. An independently created file blocks installation. Rollback removes only a file created by that release, only while it is still owned by the same plan and still has the expected digest.

```powershell
& $py -B tools/component-release.py preview weekly_map_archive.py current_map_authority.py @target
& $py -B tools/component-release.py plan weekly_map_archive.py current_map_authority.py @target
& $py -B tools/component-release.py preview T/HousebotConversation/sensory-tools.cjs history_sensor.py segment_inference_libre.py @target
& $py -B tools/component-release.py plan T/HousebotConversation/sensory-tools.cjs history_sensor.py segment_inference_libre.py @target
```

Choose the plan for the change under review. Re-plan outstanding changes after a different plan mutates the assembly. The same apply, verify and rollback commands work for mixed plans. Pass actual imported consumers via `--owner` for Python services. Planning helper files alone does not restart a watcher. Include the intended importer if that code changed. A CommonJS module is checked with Node before activation. Fresh controller and MCP invocations resolve it on the next process start. Existing CommonJS module caches stay with their process. Use a fresh process to test the changed operation, and the normal service lifecycle for a long-running process that actually caches it. A module release never initiates an unrelated desktop restart.

## Read the existing controller without autostart

Use the installed Windows account’s local application data and the existing machine profile. Run in a local PowerShell session. The owner prefix is for the actual operator's own paired CLI. Use normal agent roles for ordinary operations. Never paste credentials into a command or log an entire message response.

```powershell
$env:LOCALAPPDATA = [Environment]::GetFolderPath('LocalApplicationData')
$env:HOUSEBOT_MACHINE_CONFIG = (Resolve-Path ../turtle-hares/config/local.json).Path
$env:HOUSEBOT_CONTROLLER_PORT = '3210'
$env:HOUSEBOT_EXISTING_ONLY = '1'
$controller = (Resolve-Path ../housebot-local/current/turtle-hares/controller.cjs).Path
$page = node $controller owner phone_messages '{"limit":40}' | ConvertFrom-Json
$page.nextAfterSequence
```

Use the returned cursor for subsequent reads. If the live controller is slow or offline, existing-only mode returns the connection failure and does not invoke the launcher. The controller links to the existing profile and desktop using their standard installed SDK and operating system account.

## Raw snapshot broker

Edit `modules/sensors/ingress/raw-snapshot-broker.py.in`. Keep the template bindings intact. The existing Windows renderer supplies the encoder directory and replaces just the home root expression with `pathlib.Path(__file__).resolve().parents[2]`. The raw transport, camera owner and every FFmpeg argument come from the reviewed module. A plan automatically selects every matching registered broker route. On this host the permanent receipt identifiers are 25096 for Kitchen and 33992 for Living. Look up current PIDs via the receipt. Do not start another input.

```powershell
& $py -B tools/component-release.py preview H/research/compile-pause-ingress/raw-snapshot-broker.py @target
& $py -B tools/component-release.py plan H/research/compile-pause-ingress/raw-snapshot-broker.py @target
```

Use the returned plan ID with apply and rollback. Both registered processes share one installed file. Both must be represented before activation. The launcher stops the registered workers, closes their specific child pipes, replaces the source once and resumes each owner. Confirm frame timestamps, decode receipts and camera epochs after the change. Do not mistake an OS receipt clock for exposure synchronization.

## Station viewer

The current Station preview server loads the room viewer from its bound state root's sibling source directory. Keep the same deployed Station and use its approved `service.ps1` only for a server or configuration change. Ordinary viewer updates need no restart. The existing default Gaussian and measured-surface view must remain available.

```powershell
& $py -B tools/component-release.py preview H/src/housebot/interfaces/splat-viewer/room-viewer.mjs @target
& $py -B tools/component-release.py plan H/src/housebot/interfaces/splat-viewer/room-viewer.mjs @target
```

Include `H/src/housebot/interfaces/splat-viewer/current-preview.html` alongside the viewer only when the entry HTML changes. The canonical sources are under `modules/home/interfaces/splat-viewer`. Use apply and rollback as above. After a change compare the fresh HTTP response byte-for-byte with the emitted file. The page is served on the existing local Station origin at `/housebot/splat-viewer/current-preview.html` and the script at `/housebot/splat-viewer/room-viewer.mjs`. Test the default and the optional mode independently. A user-selected refresh in that view obtains the changed module. Leave the main Station layout, native render jobs and historical assets alone.

For a future restart on this host, use the same verified root and native lifecycle helper. Set `$env:TH_HOUSEBOT_STATE=(Join-Path (Resolve-Path ../housebot-local/current/housebot).Path 'state')` for that launcher invocation. Its state directory resolves to the original state and its sibling source tree resolves to the installed release. To roll back a root switch, rebind the original state path before using that same lifecycle helper. This is independent of an ordinary JavaScript release.

## Adopted registration and pose routes

The independently adopted registrar is route 32060. The direct pose stream is route 34376. Verify the current owners with the two commands below. Route numbers are stable. Process IDs and Windows startup PID files can be stale. The scheduled calibration task is a startup fallback. Its launcher returns when an existing camera registrar already owns the OS lock. When the task is Ready and the adopted receipt matches, use the scoped workflow for the adopted owner. Do not stop or relaunch the startup task. Confirm there is no pending child solver. The inspect action checks for dependent children.

```powershell
& $py -B tools/worker-route.py inspect --pid 32060 @target
& $py -B tools/worker-route.py inspect --pid 34376 @target
```

Direct edits to either registered entrypoint automatically select its owner. For a shared imported Python file, add `--owner 32060 --owner 34376` when both import it. Review the plan's worker list and apply with sufficient model initialization time. Verify the current registrar, frame receipts and actual pose heartbeat before closing the change. Restore by the plan ID if needed. Apply and rollback each capture their own before and after worker receipts.

## Native camera offload coordinator

The Windows adapter for `H/research/native-camera-stage/automatic_offload_coordinator.py` binds INSTALL to the installed program directory. ROOT remains the original private native-camera-stage location. This preserves existing state, bundles, checkpoint and cache references. Only child script lookup uses INSTALL. The scheduled job identity is unchanged. The ordinary next invocation loads the changed module. Do not create a daemon or start an extra offload cycle.

```powershell
& $py -B tools/component-release.py preview automatic_offload_coordinator.py @target
& $py -B tools/component-release.py plan automatic_offload_coordinator.py @target
```

Use the returned plan ID for the same apply and rollback commands. A coordinator-only plan should list that single file and no worker receipts. Verify the scheduled task's normal completion receipt after its next invocation.

## Scoped Station projection

This route is separate from the room viewer. It affects only the installed Station reader and renderer. The canonical sources are `modules/station/experimental/station-housebot-read.mjs.in` and `modules/station/experimental/station-housebot.mjs`. Do not copy them directly to the running display. The original source and the installed code can legitimately differ.

```powershell
$station = @('--platform','../turtle-hares','--stage','../housebot-local/current')
node tools/station-components.mjs plan @station --candidate <reviewed-folder>
node tools/station-components.mjs inspect @station --id <plan-id>
```

The candidate folder contains both source filenames, including the .in suffix on the reader. Omit the candidate option to plan from the canonical checkout. The plan expands only reviewed template bindings and runs the existing Station three-way merge against the installed preimages. The operator plan holds before and after copies, actual hashes and the previous release ledger. Compare the installed differences and run the projection tests on the merged after files. Keep the default viewer, fallback path and admission rules intact. Conflicts need reconciliation.

After the lane has adopted the reviewed candidate in the canonical checkout and checked its merged results, run `node tools/station-components.mjs apply @station --id <plan-id>` at the coordinated window. It requires the canonical candidate digest, original plan preimages and unchanged unrelated assets. It uses the existing Station lock, activation, service, verification and reload helpers with the migrated state root. The original commit ledger is retained, and the scoped operation records its own active receipt. Keep the previous ledger and review existing differences before any full Station release. To restore that exact overlay run `node tools/station-components.mjs rollback @station --id <plan-id>`. This cannot roll back unrelated files.

## Browser sensor producer

`modules/browser.json` maps sensor/sensors.mjs to `modules/media/sensor-video-efficiency/sensors.mjs` and the browser LiveKit producer to `modules/client-home/integration/sensor/sensor-browser-livekit-producer.candidate.mjs`. They are distinct from the portable sampled input adapter. Keep the browser microphone, device lease, camera permission and calling routes unchanged during a recovery fix.

Use the current verified private browser release site, not the initial client baseline, for a sensor-only build. Run the lane's targeted recovery tests first.

```powershell
node tools/deployed-ui.mjs <current-private-site> <fresh-private-stage> <next-hub-version> --sensor-only
```

This only stages. The command preserves the source page outside the two chosen modules and the cache wiring. It advances the sensor worker, entry and index together and uses the original hub stamper for the four mandatory app assets. Inspect updates.json for exactly that scope. Obtain fresh preimage hashes for this particular deployment, rehearse activation and restoration, and serialize the existing hub static-release installation with other browser releases. Verify the updated resources over HTTPS. No receiver signing, new enrollment, browser permissions or capture action is part of staging.

## Guest native clock reader

The supported standalone guest clock ES module is `H/research/spectate/guest-full-stage/native-clock-source.candidate.mjs`, from `modules/guest/spectate/guest-full-stage/native-clock-source.candidate.mjs`. It is always a one-file plan. No generic ES module path, extra worker or new guest publisher is accepted.

```powershell
& $py -B tools/component-release.py preview H/research/spectate/guest-full-stage/native-clock-source.candidate.mjs @target
& $py -B tools/component-release.py plan H/research/spectate/guest-full-stage/native-clock-source.candidate.mjs @target
```

Use the returned ID with apply and rollback during the coordinated guest slot. The guest section identifies the existing guest worker separately from Python workerReceipts. The helper validates the incumbent PID, creation time, launcher, flags and exact script, preserves the approved source registry and uses the original guest worker lifecycle. A running child publisher must finish first. Inspect and plan can run during playback. If the release is held for active media, retry after that session has closed. A stale preimage or worker change requires a new plan. Success requires a fresh owner-poll-ready receipt and matching process identity. A failed launch restores the old code and receipt and resumes the guest reader. Verify both native owner support responses, the paired camera interface and a previously working camera or kiosk. The lifecycle receipt alone is not proof of a usable feed.

Use `& $py -B tests/guest-clock-release.py` for disposable process and receipt tests. That test never accesses the live account or media.

## Guest camera dimensions metadata

The existing Guest read worker owns the two imported ES modules `H/research/spectate/guest-full-stage/owner-livekit-runtime.candidate.mjs` and `H/research/spectate/guest-full-stage/guest-publishing-support.mjs` (canonical sources in `modules/guest/spectate/guest-full-stage/`, the latter is a rendered `.mjs.in` template). The exact pair must be planned together and cannot include another worker, clock module or component. This uses the existing guest lifecycle, preserving the source registry and requiring an idle media window and fresh authenticated polling after activation. It also serves paired owner camera requests through the existing encrypted broker.

```powershell
& $py -B tools/component-release.py plan H/research/spectate/guest-full-stage/owner-livekit-runtime.candidate.mjs H/research/spectate/guest-full-stage/guest-publishing-support.mjs @target
```

Use the returned plan-specific `apply` / `rollback` as above. The plan verifies both preimages and rendered source digests and changes only these two imported modules. Recheck native and sampled support receipts, with valid measured dimensions or omission when unavailable, without publishing a new stream or opening a guest session solely to test. Run `& $py -B tests/guest-dimensions-release.py` for disposable pair-scoped activation, rollback and failed readiness tests.

## Shared authoritative map reader

The existing owner publisher and guest read worker import distinct ordinary installed copies of one canonical map reader: `modules/guest/guest-progressive-map/real-reader.progressive-candidate.mjs`. A release must include both mapped H/ paths together and no unrelated module, worker or permission change. The same source digest and rendered bytes are required, and the existing owner and guest lifecycle owners are both inspected, drained, resumed and verified against exact assembly preimages. No active call or guest publisher is permitted during the coordinated maintenance window.

```powershell
& $py -B tools/component-release.py plan H/research/guest-progressive-map-stage/real-reader.progressive-candidate.mjs H/research/spectate/guest-full-stage/real-reader.progressive-candidate.mjs @target
```

Use the existing plan-specific apply/rollback. Recheck real Station `mapCameras` output and both owner/guest filtered projections; no new grant or sensor capture. Preserve authoritative registered frustums across transient availability, clear explicit relocation and genuine access loss.


## Recover an exited independent assembled worker

An existing assembled worker that exited unexpectedly has a stale route receipt, not a deliberately drained receipt. Check the exact recorded process identity and the original exit log first. Resolve the resource or dependency failure before retrying. Recovery reuses the recorded launcher, arguments, working directory, priority and existing assembly environment. It checks both source identities against the current assembly, refuses a matching live owner or duplicate, serializes recovery of the same receipt with an OS lock, and only replaces the receipt after the existing launcher passes validation. A failed launch leaves the old receipt in place. This does not restart managed scheduled services or change sensor, model, or recording scope.

```powershell
& $py -B tools/worker-route.py recover --pid $routeReceipt @target
```

Use the route receipt number, not an unrelated current PID. After recovery, verify real fresh output from the expected source and monitor the resource that caused the exit. `resume` still applies only to an intentionally drained receipt. The isolated Windows fixture `tools/test-worker-route-recovery.py` exercises the exact route code with generated source and process receipts, not live workers.

## Owner Home music

The paired owner Home uses the existing Rain media provider and typed music actions. Release the two owner modules together, or the mapped `home-music-provider.mjs` alone when only its implementation changes, using the supported existing owner publisher lifecycle. A publisher-only or arbitrary mixed release is not supported. Confirm that no intercom is active before applying; do not alter pairing or guest authority. Use the actual resolved assembly path, not an unresolved alias; preview and plan do not restart anything.

```powershell
& $py -B tools/component-release.py preview H/research/housebot-app-stage/publisher-entry.mjs H/research/housebot-app-stage/home-music-provider.mjs @target
& $py -B tools/component-release.py plan H/research/housebot-app-stage/publisher-entry.mjs H/research/housebot-app-stage/home-music-provider.mjs @target
```

Verify the exact owner publisher readiness receipt and read-only current music status after activation. Use the plan ID and the existing rollback procedure if the publisher fails to return. Never execute a playback command just to test deployment.

## Owner room capture

The existing paired owner publisher owns the capture store and partial-media validator. Release both mapped modules together using the same normal owner lifecycle; do not mix with another component, change grants or restart an active call or recording. The native partial-media check accepts only a verified decoded video interval and trims audio to the verified video end; unsaved or discarded drafts are not promoted.

Use the resolved assembly path and the normal existing `preview`, `plan`, `apply` and `rollback` commands. Select exactly `H/research/housebot-app-stage/room-capture-store.mjs` and `H/research/housebot-app-stage/room-capture-partial.mjs`. Confirm a quiet capture and intercom window before activation; verify the original owner publisher returns connected with pairing intact. Never record a real room as a deployment check.

Generated verification: run `node tests/room-capture-partial-native.mjs` and `node tests/room-capture-partial-store.mjs` on a host with FFmpeg and FFprobe. On Windows, `python -B tests/owner-capture-component.py` rehearses the exact two-module scope and rollback with a disposable owner fixture. The optional browser fixture `node tests/room-capture-288-browser.mjs <neutral-assembly> <regenerated-288-site> [full|partial]` uses fake browser media and a generated encrypted owner transport only. Set `PLAYWRIGHT_MODULE`, `CHROMIUM_PATH` and (if necessary) `HOUSEBOT_WS_PACKAGE` to a compatible local dependency environment. No production recording or playback is part of these checks.


## Kiosk Unified legacy Windows owner

The mapped Kiosk server and complete web assets live under `modules/native/dot-box-kiosk-unified-stage`. Now playing reuses the existing local feature relay media events and the Station media presenter, not another music provider. The existing Kiosk also requires its local feature relay, visualizer assets, Three.js, and optional configured archive/simulation services. This does not install those independent services or claim an assembled cross-platform display lifecycle.

For an existing **legacy Windows** owner, run `python -B tools/kiosk-unified-release.py plan --platform <legacy-platform-root> --home <home-root> --review <private-fresh-directory>`; review the exact source hashes and owner binding, verify no current call or room capture, then use `apply` with the same arguments and the approved `--plan-sha`. The operator refuses an assembled authority, verifies the exact isolated incumbent console pair, and uses ordinary Ctrl+C and normal relaunch only for server/controller changes. An index-only change is an atomic static CAS while the same Kiosk remains background, without a server restart. Use `restore` with the same approved plan and recorded receipt for exact rollback. It never stops the separate TV owner/browser, changes pairing, modifies queue data, or forces a process exit. A normal same-background document reload through the existing owner TV controller makes an approved static update visible; do not interrupt foreground activity.

Neutral regressions: `python -B tests/kiosk-release-transaction.py`, `python -B tests/kiosk-now-playing-cache.py <assembled-kiosk-root>`, and on Windows `python -B tests/kiosk-console-lifecycle.py <existing-test-python-venv> <assembled-kiosk-root>` (disposable generated console only). The actual rendered neutral Kiosk test is `node tests/kiosk-now-playing.mjs`, with `KIOSK_ROOT`, `PYTHON_EXE`, `THREE_ROOT`, `MUSIC_SHADER_ROOT`, `MEDIA_PRESENTER`, `PLAYWRIGHT_MODULE`, and `CHROMIUM_EXECUTABLE` pointing at locally available neutral runtime dependencies. It runs the actual server/entrypoint with generated media receipts, never real playback.
