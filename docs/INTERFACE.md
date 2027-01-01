# One UI for two apps

**Edit `packages/ui/theme.css` to change the palette.** Both apps and the device setup view use the same semantic roles. The existing variable Noto Sans Mono font supplies upright typography at the original app's sizes and weights. The original reference is recorded in `tools/sources.json` and the type rules live in `packages/ui/typography.css`.

The approved mark is a plain cuboid. [packages/ui/brand.mjs](../packages/ui/brand.mjs) contains the seven shared vertices on a 1024-unit square. The black background extends 172 units past the colored outline on each edge. The blue top, yellow left and red right faces contain no text. The app name sits to the right in lowercase Noto Sans Mono at weight 720 with −0.07 em letter spacing. The same link, font, vector, icon assets and component serve both apps.

| Token | Color | Role |
|---|---|---|
| `--background` | `#000000` | True black |
| `--brand-primary` | `#098DEB` | Mark top, primary actions, active navigation, selection, knowledge, object marks and camera bases |
| `--workspace` | `#130D21` | Solid app and safe-area canvas |
| `--surface` | `#000000` | Black media and settings cards |
| `--status-good` | `#F5D000` | Mark left face, online, ready, healthy, paired, completed and active meeting states |
| `--status-bad` | `#FF343D` | Mark right face, offline, stale and failed states, alerts and end actions |

The two manifests retain distinct app IDs, scope and start URLs. The home-only release excludes the harness manifest and app. The browser setup page is part of the home. Shared SVG, 16/32/48 px ICO, 180 px Apple touch icon, and 192/512/1024 px PNGs are built from the same mark. The variable font is served locally under the original name. The SIL Open Font License is included under `notices/`. To rebuild after an approved vector or token change run `node tools/brand-assets.mjs` with the browser QA setup in [verification](VERIFICATION.md).

Last-known cameras use dashed outlines, open bases and a text label. They do not count toward current registered positions. Unknown states and fixed furniture remain neutral. Geometry overlays leave RGB image, textured mesh and splat colors alone. Sparse position-only points use neutral gray because that projection contains no RGB values.

## Installed applications

The live client uses a near-black blue-purple canvas under black panels, 6px outside corners and 4px controls. The main Station page supplied the composition reference and measured corner radius. Its layout remains independent. Each app applies the same canvas from initial HTML through manifest and full-screen presentation. Safe-area space belongs outside the bottom bar. The black bar is 54 CSS pixels tall with 46-pixel targets and 4 pixels of padding at both edges.

- Room keeps one measured Gaussian scene mounted beside the camera strip. The same media host expands to a camera grid. Switching views does not replace the renderer or duplicate the acquisition service.
- Calls opens recorded call history directly. The general history interface is absent from normal navigation. Existing archives, agent queries, recording permissions and playback commands remain intact.
- Settings groups devices, call preferences and guest access. Scan room and manual optical sync are in their respective views.
- The workspace separates Chat, Cards, Tasks and Agents from utilities. Inactive tabs restore their contents and position. Selecting a current tab returns to its initial position before a subsequent selection requests a refresh.
- The browser layout source is in packages/ui/composition.mjs, navigation.mjs, call-row.mjs, station-layout.css, scene.css, product-frame.css, tabs.css and workspace.css. Both app profiles use the palette in packages/ui/theme.css. The standalone app has a separate compact installer and provider surface.

## Standalone profile

| Surface | Primary route and form | Implementation |
|---|---|---|
| First owner | Setup QR → paired browser | Working isolated issuer and profile storage |
| New screen | `/device/` → on-screen code → name, optional hint and capability choices | Working. No device camera needed |
| Both apps | Pair device → read or scan → match tag → approve → device completion | One component and one authority. Preview uses an in-page generated screen |
| Devices | Select a row → edit name or location → save | Durable registry and shared projection |
| Room | Turn, switch layers, select camera, microphone or object, open device list | Original phone scan and unscaled candidate in fresh homes. Station geometry where configured. Preview is illustrative. |
| Cameras | Zoom, inspect sync basis, choose a source or enroll a device | Authenticated JPEG on the fresh media profile. Generated video and read-only status tests for existing providers. |
| Intercom | Select input, playback and destination. Enter, mute, change output or end a preview call | Local UI state. No live room join or recording |
| More | Activity time range, knowledge with uncertainty, browser access and home settings | Installed activity uses Station reports. Preview object details remain illustrative. Registration and paired-device settings use the actual service |
| Harness | Agents, projects, chat, tasks, claims, spatial notes, schedules and preferences | Persistent local workspace with generated delivery tests. See [the workflow audit](HARNESS.md). |
| Service mode | Room, Cameras, Station, Sensors, Intercom, Agents and Devices | Current installed metadata and authorized roster. No sample readings on a real home. See [provider results](PROVIDERS.md). |

## Shared source

- `packages/ui/components.mjs` owns the app shell, controls, status text, icon paths, dialog, form fields, tabs, rows, buttons, navigation and toast.
- `packages/ui/app.mjs` handles shared routes, refresh, lifecycle and cross-app navigation. `packages/ui/devices.mjs` owns device rows, edits, scan and approval.
- `packages/enrollment` holds display, camera decoding and the enrollment client. `apps/housebot` and `apps/harness` import the same functions. `apps/device` is the setup surface of a browser endpoint.
- `packages/media` retains original playback, camera and measured-room modules. `packages/providers` reuses Station geometry, registration and intercom logic. `services/providers` connects to operator-selected local providers. Real room media still needs an authorized transport, matched rendering libraries and physical playback tests.

## Acceptance before switching apps

Compare a real measured-room frame against the correct calibrated map and camera epoch. Compare source age and independent viewer latency under archive load. Verify calls, original guest scopes, device controls, playback references and recording finalization end to end. Match existing agent tools, task links, approvals, workspaces, schedules, notifications, speech, settings and history before retiring their current surfaces. The fixture pass proves first-use interaction and shared components. It does not establish full feature parity.
