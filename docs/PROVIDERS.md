# Connect existing providers

The new home starts independently. A paired owner can add existing providers on the same machine through the private `home.json`. This version reads the installed Station projection and intercom status, and calls the optional existing harness controller for its current roster and system health. The provider code does not start a second capture, state estimator, agent or call.

## Operator setup

1. Have the owner's coding agent identify the intended home, its existing Station display origin, the local intercom bridge and the installed controller entrypoint. Use the installation's known, approved configuration. Do not guess ports or move credentials between homes.
2. Add only available services to a `providers` object in the existing external `home.json`. Retain the current home name, HTTPS origin, port and identity. The values shown here are placeholders.

```json
{
  "harness": true,
  "providers": {
    "stationOrigin": "http://127.0.0.1:<station-port>",
    "intercomOrigin": "http://127.0.0.1:<intercom-port>",
    "controllerFile": "<absolute path to installed controller.cjs>"
  }
}
```

3. Replace each placeholder, omitting unavailable fields. The local origins identify the services on the same trusted host. A cloud VM cannot reach another machine's loopback. Do not expose local control ports to compensate. The controller path loads operator-trusted code in the server process. The optional harness must be enabled for that adapter. A home without these services should leave the block out.
4. Start the isolated release with its own private data directory and port. Use only the intended paired owner. The operator must approve the connection between that owner registry and the existing providers. Do not initialize a new registry on top of an old one. Use the same existing provider authentication and roles during cutover.
5. Open **Room**, **Cameras**, **Intercom**, **More → Station**, **More → Sensors**, and **housebot harness → Agents**, and **More → Settings → System health** as applicable. Refresh reads the selected view again. Home configuration is server-side. The browser cannot submit an alternative controller path or a source URL.
6. To disconnect, restore the prior home configuration and restart just this release. The original Station, live publishers, credentials and capabilities remain untouched.

## Tested boundaries

| Surface | Real read in isolated instance | Generated integration proof | Work left |
|---|---|---|---|
| Room | Station supplied a measured outline, sparse points, geometry provenance, walls and eligible camera positions. The renderer reuses Station's isometric transform, registration labels and calibrated frustum projection. | Original owner shared inventory and map operations, fresh publisher session and encrypted client, nonrectangular fixture. | Dense assets, full progressive viewer, cross-origin profile migration and owner-side comparison. |
| Cameras | The installed status records were deduplicated by source ID. Actual timestamps, dimensions, transport, registration and watchdog fields are shown when present. No live image requests. | Original verified sampled-frame path through the owner publisher with generated pixels. The optional encoded video proof uses only FFmpeg-generated frames. | Real stream latency, independent subscriber behavior and camera controls during an authorized window. |
| Station | Current map and camera health from the existing display service. | Same projection and rendering with synthetic source records. | Remaining Station displays including the full operation console. |
| Sensors | Existing host IDs, labels and endpoints, independent of new registration records. | Browser source registration and the original sensor.names.inventory operation. | Rehearse full legacy profile adoption on an authorized private copy. |
| Activity | The existing read-only Station statistics endpoint returned 24 categories and both weekly and monthly series. Coverage comes from the source. | Missing coverage versus a sampled zero and projection of report metadata are tested. | Full history, subscriptions and duration views remain with the existing app. |
| Intercom | The operator's existing list endpoint returned host readiness, pending and active counts and group-control support. No live call was opened, accepted, rejected, ended or recorded. | Existing Station bridge checked the host, generated incoming request, accepted and ended it through the original publisher. | Physical calls, guest media, AEC, output routing, recording finalization and failover. |
| System health | The existing authenticated controller reports coordinator state, model, queue counts, phone status and receiver health. | The data projection excludes private job rows, messages and operation links. | Control actions and usage plots remain with the original application. |
| Agents | The installed controller's ordinary authenticated agent_roster read populated the app with its actual members and status. | Generated agentList response, local task links, private drafts, settings and explicit delivery to a generated recipient. | Production chat and board synchronization, automated execution, public activity and receiver parity. See [the full harness audit](HARNESS.md). |

On the observed installation the read-only browser pass returned one outline, four sensor hosts, four distinct camera entries and 27 agent records. These counts are a point-in-time observation. They are never used as installation requirements. The intercom host reported ready with no active or waiting participants at the list check. No original home data or screenshots from this pass are shipped.

## Authorization and transport

The installed check pairs a fresh test owner to a disposable loopback instance. The new server checks the owner against its registry before and after each provider read. Station uses its local display API. The local intercom adapter issues only its existing list operation. The roster uses the controller's normal authenticated context. These are distinct access paths. The development thread did not receive a native registered-agent sensing grant.

The authenticated wire proof uses generated desk and viewer identities, a one-use test admission and the original housebot WebSocket lane, publisher, scoped viewer channel, request framing and shared-read checks. The proof does not reuse a real phone key or claim to test the production owner's private channel. The application retains one outstanding request per original client. Direct media and call control are available only when an existing authorized adapter supplies them through `serve({folder, adapters})`. See `tests/fixtures/owner-wire.mjs` for the exact bindings.

Activity is under More when the Station provider is available. The app preserves the reporting service’s time zone and the original week, month and year choices. Current counts are lower bounds. Choosing recent reports requests only the original latest 30 status and time fields for the selected category. No hook is invoked.

The Station display path projects fields consumed by the UI. It drops frame sketches, recognition history, private query logs and unrelated state. Metadata-only mode never opens a media session. The app labels missing providers and uncertain geometry. A registration or ready service cannot prove that media is fresh.

## Reproduce

For the browser checks use the Playwright setup in [verification](VERIFICATION.md). The generated wire test uses the existing Node `ws` WebSocket server implementation. Provide `WS_MODULE` pointing at a QA installation's ws wrapper.mjs, or resolve ws from that environment. No package installation is needed for ordinary enrollment.

```sh
node tests/providers.mjs
node tests/providers.mjs --video
```

The video case needs FFmpeg with libx264 and a browser with AVC MediaSource support. For the installed case, the owner must authorize the local read. Provide the existing three local endpoints. This command runs only the browser metadata checks. It never writes screenshots, exercises controls or requests images in this mode.

```sh
node tests/providers.mjs --station <station-origin> --intercom <intercom-origin> --controller <controller-path>
```

The test instance and its generated data are discarded. No existing service is restarted.
