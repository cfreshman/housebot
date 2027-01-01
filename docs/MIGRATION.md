# From two source trees to one housebot release

## Current boundary

Use [the assembly and rollback procedure](CUTOVER.md) to build the existing system. The full module tree includes current sensing, media, native adapters, original browser clients, relay and deployment scripts. The small standalone app is an additional installation profile. [The layout](../modules/layout.json) records the original path and digest for each selected implementation. Repeated import paths resolve through the shared source or [aliases](../modules/links.json). No installer creates a second writer for an existing home.

The isolated release contains home enrollment, two apps, browser capability registration and reusable clock, perception, intercom, geometry, action and optional harness modules. Six views now display installed metadata. The [provider matrix](PROVIDERS.md) distinguishes the authenticated controller, local projection, generated wire and pending physical acceptance. Keep the current installation serving the home.

The migration was checked against the local robotics architecture, algorithm catalog, user request ledger, core infrastructure audit and native clocks and lifecycle notes dated December 29–31, 2026. Those operational documents contain private context and stay outside this release. A single home has one geometric authority, one canonical Trigraph semantic model and independently retained observation evidence. Agents consume authorized evidence. Acquisition, control and calls do not wait for an LLM.

The housebot checkout had no Git HEAD when inspected. The second checkout's HEAD alone did not identify the running tree. [Reviewed source mappings](../tools/sources.json) pin each imported input by content, including the original and the approved clock candidate. Exact entries are byte-identical. Adapted entries are independently reviewed extractions. Base entries mark the prior contract.

## What starts today

- The existing desktop launcher invokes `node server.mjs --open`. The process creates mobile and bridge services, prepares the receiver and starts the optional components. `messages/desktop.mjs` imports shared intercom and conversation startup. `mcp.cjs` loads a per-install decision config. A standalone home must avoid this dependency chain.
- `hub/build.mjs` bundles site code and migrations with the deployment profile, paired desktop descriptor and verified signed receiver artifacts. The original hub owns the current paired phone, socket tickets, origin checks and live relay lanes. Compiled receiver files, signed manifests, site bundles and private release configuration stay with the operator.
- Windows scheduled tasks already own browser sensor publishing, remote microphone receive and speech. Other scheduled entries cover archive and calibration. Task definitions can be ready or disabled. A process list alone cannot establish healthy sensing. Current receivers and operating-system service managers retain ownership.
- The owner publisher and sensor publisher run from separate research paths. Capture, archive, world and model workers also run from both source and research locations. The generated new service has no supervisor for those processes.

## Component map

H denotes the original home checkout. T denotes the former Turtle Hares checkout. The first two columns describe the original owners and their reusable interfaces. The [assembly map](CUTOVER.md) lists the full provider groups that back them. Imported components in the table describe the standalone profile.

| Existing implementation | Unified destination | Preserve and migrate |
|---|---|---|
| H examples, adapters, runtime | examples/capabilities, src/housebot/adapters and runtime | Neutral descriptors, registration, observation IDs, rational timebases and cooperative resource locks imported. Externalize endpoint resolution and machine profiles. |
| H research/compile-pause-*/ transport-only and raw-snapshot-broker, perception/local_udp_fanout, rtmp-local-bakeoff | native/video and src/housebot/perception | One acquisition owner. Keep direct UDP fanout, original datagrams and source timing. Existing downstream FFmpeg tee trials added latency or lost initial packets. No raw-path replacement. |
| H capture_pts_pipe, ts_clock_probe, sample_freshness, clock-witness | src/housebot/perception and native/windows | Imported. Preserve arrival domain and original source. Add QPC/precise UTC as separate optional evidence. No exposure inference. |
| H camera_recovery_snapshot, cohn_reconnect_ble, native-camera-stage and browser ingest | native/cameras and packages/devices/browser | Existing provisioned camera control, authenticated native inputs and browser source registration. Existing native camera and registration implementations are in modules/sensors. The standalone app uses browser registration. |
| H question-loop-stage sensor_archive, local_clip_broker, transport_archive_subscriber and resilient candidate | modules/media and modules/world | Preserve inline and subscriber paths, exact evidence IDs, gaps, retention policy, indexes and independent backpressure. Do not import actual stores. |
| H live_pose_snapshot_broker, latest_common_pose_stream, MediaPipe, Faster VoxelPose, masks and cutout | src/housebot/perception and integrations/pose | Preserve one pending frame per source and one replaceable tuple, epoch and monotonic checks. Keep verified 2D fallback and cutouts before retiring duplicate inference. |
| H room-capture-index consume, sfm_watch, dense_candidate, COLMAP and reconstruction | integrations/mapping and src/housebot/world | Keep map and transform hashes, metric qualification, calibration generations, directed transforms and held-out verification. No rejected room outline promotion. |
| H camera_registration_runtime, floor_tracking, zone_world, object_registry, occupancy, hull, projection, daily events, actions and statistics | src/housebot/world | Registration guard, object epoch and appearance projection imported. Preserve observations, uncertainty, time validity and application-specific read projections. Replace fixed source names before moving remaining services. |
| H knowledge-ledger-stage, spatial tools and T HousebotConversation | services/world and harness/tools | Graph read projection and lossless integer handling imported. Keep one Trigraph with evidence, permissions and historical links. No duplicate semantic store or separate agent graph. |
| H body, brain, sensory cues, dreamer, avatar, robotics and model research | integrations, harness and offline evaluation | Retain algorithms and bring in only specific validated adapters with dependencies, licenses, resources and regression evidence. Native ROS2 metadata adapter imported. DDS is optional. |
| T Housebot/intercom, WindowsSpeaker, WindowsPlaybackReference, RainHost, messages/audio and H remote microphones | packages/media/intercom, src/housebot/intercom, native/audio | Packet provenance, owner epoch, playback graph and worklet imported. Preserve native capture spans, AEC, raw/clean separation, sample alignment, speaker references and independent media continuity. |
| T Housebot/guest, existing LiveKit and MediaMTX, owner registered publisher and guest read worker | services/intercom, integrations/livekit and guest adapters | Keep room grants, guest versus owner boundaries, track selection, E2EE, calls and recording finalization. No substitute publisher or room join. |
| H housebot-app-stage, sensor-qr-core, ipad-sensor-stage and T hub housebot lanes | services/enrollment, packages/enrollment, apps/device | Adapted original reverse-QR broker, application grants, endpoint IDs and source table. See [pairing matrix](PAIRING.md). Original publisher still owns live access. |
| T messages/site/public/housebot and T Station/runtime plus experimental overlays | apps/housebot and packages/ui, media and wire | New UI and shared tokens. Wire, phone clock, camera and room adapters imported. Keep Station's display and actual data providers until side-by-side review. |
| T mobile site, board, table, desktop, control, bridge, mcp, model and worker runners | apps/harness, harness/enrollment, harness/tools, modules/harness and modules/desktop | Board invite and claim adapters imported. Preserve existing grants, confirmations, cancellation, conversation ownership, work checkpoints, signed receiver setup, credentials and local model selection. |
| T control/action-result, sensor-control, music, speaker groups, lighting, Rain and display routes | packages/control, devices and platform-specific adapters | Action receipt and browser pause implementation imported. Keep request, controller response and independent physical effect distinct. Hardware mappings stay outside stock config. |
| T Kiosk variants, Station mirror, archive, libraries, voice notes, pinball and experiments | Optional applications, adapters or retained archives | Keep the actual owner-selected displays and existing integrations. Exclude generated artwork, private collections, model assets, recordings and research scratch. |
| T original nested Housebot source, hub builds, control scripts, scripts under work and runtime snapshots | Selected sources in modules, native and relay | Prefer the verified active entrypoint by hash. A staged suffix can denote an active implementation. No recursive import or assumption that an older mirror is canonical. |

## Portability audit

Static audit of the reference sources grouped files by four matching patterns. The groups overlap and include harmless strings. They indicate review work, not a count of secrets.

| Sample | Files | Machine paths | Named locations, hosts or legacy namespace | Loopback or port literals | State, credential or DB patterns |
|---|---:|---:|---:|---:|---:|
| Home Python source |119|45|50|26|23|
| Desktop, hub and RPC entrypoints |9|1|4|8|9|
| Publishers and active research entrypoints |10|2|2|3|7|
| Browser app modules excluding vendor and old candidates |30|0|2|6|8|

The original on-demand vision adapter assumes a local configuration, selected cameras, a pin, a receiver and an executable. Keep these private prerequisites separate from general home startup. The original hub requires an already-paired descriptor, signed receiver files, board and release IDs, persistent SQLite/bucket data, allowed origins and account-bound deployment settings. One browser snapshot still expects a fixed public domain and a specific local issuer port. Other components assume a user directory, remote aliases or serial device. These are migration inputs, never defaults.

The fresh path replaces those dependencies with one operator-selected origin, internal port, private identity and grant file. It uses no generated profile, legacy network endpoint, hidden installation file, signed worker or remote account. The historical namespace string in `packages/wire/identity.mjs` is preserved solely as a protocol label. It is not a network destination. Keep active clocks, installed upstream versions and private provisioning separately recorded by the home administrator.

## Reversible sequence

Run the two source comparisons, assemble a new external tree, verify the application and worker graphs, and compare authorized reads before proposing a switch. See [assembly, handoff and rollback](CUTOVER.md) for commands, external inputs, ownership transfer and recovery. Independent beta hardware qualification follows its own schedule. No public repository, active credential, service definition or release route is changed by these commands.
