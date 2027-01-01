# Set up housebot

## Start with the repository link

**Prerequisite for the owner** â€” Access to Codex or an equivalent coding agent that can inspect the repository, configure the chosen host, troubleshoot hardware and assist with upgrades. This is the home's systems administrator. It can work on demand. Installing the optional harness or continuously running a model at home is unnecessary.

A person can start with the repository link. The normal path is **pair the owner phone â†’ scan the room â†’ process the first map â†’ pair fixed cameras â†’ verify automatic placement**. The scan is recommended. Compatible sensors also work without a map. Never ask for manual coordinates, distances or a physical transform.

Choose the installation profile up front. The media profile below runs the original phone capture, CPU mapping, browser camera and microphone processing without an existing Station, private desktop or agent host. The smaller enrollment check only verifies account and device registration. Neither proves a working physical home. Live group intercom, production archives and remote agent execution still require their existing providers.

### First conversation for the installer

1. Find out the first thing the person wants to do, what screens and devices they have, and whether they want a local trial or access from other devices.
2. Check available OS, Node, Python, browser and free ports without starting sensors. Ask about a server, DNS control or an existing HTTPS proxy only where relevant.
3. Offer the smallest useful setup. The local trial requires no purchase or account. Separate physical devices need a reachable HTTPS origin. An existing host with trusted HTTPS can work. A single cloud VM plus a domain or subdomain is the remote option. Explain costs and alternatives first.
4. Obtain consent for provisioning, spending, package installation, DNS or proxy changes, firewall changes, service replacement and real device pairing. Agree on the host, name, private storage and account. Use the provider's normal login flow. Keep private values out of chat, source and shell history.
5. Demonstrate the paired name, measured source status and available capabilities after a reload. A room hint is optional. Explain what is registered, which hardware has been observed, and which functions are unavailable.

## Optional native Windows audio preparation

For physical Windows speaker-reference echo cancellation, prepare the explicit upstream SpeexDSP and Windows playback-reference native build assets in the fresh inert assembly before any service launch. Follow the [native Windows audio build and preparation guide](docs/PORTABLE-NATIVE-AUDIO.md); the normal assembly verifier checks the resulting native asset digests. The enrollment-only profile does not need these Windows native packages.

## Choose a starter hardware pool

For a useful full home, the recommended starting point is one always-on home compute host with a suitable GPU, two devices with cameras, microphones and displays that can see an overlapping part of the room, and ideally a conference microphone. The home compute host supplies local perception. A remote server can provide the HTTPS entry point and enrollment. These roles can share hardware where the deployment allows it. The enrollment trial works without a GPU. No minimum GPU, memory capacity, device model or purchase has been verified for the full stack.

Inventory the computers, phones and tablets the household already owns. Reuse any device that meets the measured needs of its role, including an existing compute host.

| Role | Check before recommending it |
|---|---|
| Home compute | Identify OS, CPU, GPU and supported runtimes. Measure free memory, GPU headroom, model fit and sustained end-to-end delay under the intended concurrent workload. Check restart and power policy. |
| Two endpoint views | Use the actual browser and connection at each intended mounting point. Check overlap, occlusion, unique device identity, clock quality, interrupted permissions, sustained usable frame rate, simultaneous microphone access and screen behavior. Never infer calibration from overlap alone. |
| Room speech | Compare near and far speech, clipping, echo and playback under a real call with permission. A conference mic is preferred when it improves room coverage. Check that a separate mic can be located and associated with its actual endpoint. |
| Display and playback | Verify routing, usable output, behavior after idle, lock and reboot, and whether the app reopens with its original pairing. A device can supply just a subset of functions. |

### Which K33 can start on Wi-Fi?

**Do not buy a phone just to test this.** Start with a device already available. Carrier firmware matters even for phones with the same model name.

- Exclude Verizon and Straight Talk K33 variants from Wi-Fi-only recommendations. Owners describe activation gates in [Verizon prepaid model reviews](https://www.shopabunda.com/products/verizon-prepaid-alcatel-t513-5g-smartphone-64gb-6-75-hd-display-13mp-dual-camera-5010mah-long-lasting-battery-android-locked-to-verizon-space-gray-not-compatible-with-verizon-post-paid) and [Straight Talk buyer reports](https://business.walmart.com/reviews/product/16845857094?page=21).
- The [Boost Mobile TCL K33 5G sold new at Walmart](https://www.walmart.com/ip/16956323029) is a candidate only. [Walmart buyers](https://business.walmart.com/reviews/product/16956323029) report Wi-Fi use without a plan. [Boost Mobile's answer on Target](https://www.target.com/p/-/A-1011298181) confirms that cellular setup can be skipped for its **refurbished** model. That confirmation does not guarantee the firmware on a new retail unit.
- No physical handset has passed the housebot checklist here. Before recommending a purchase, obtain evidence for the exact stock unit's first boot without activation, QR pairing, sustained camera and microphone capture, charging under load, and recovery after lock, browser closure, Wi-Fi loss and reboot. Record OS, browser, carrier variant, duration, gaps and recovery. The Galaxy A16 remains unqualified.

### If you need to buy a compute host

Recommend a **new, turnkey prebuilt PC or Mac with a warranty**. Leave used desktops, secondhand GPUs and do-it-yourself parts lists out of the purchasing recommendations.

Use these illustrative US prices for budgeting. They are neither verified minimum specifications nor guaranteed offers. Check the exact configuration, current local price, warranty and return terms before asking the owner to approve a purchase.

| New system | Memory and storage | Example budget |
|---|---|---:|
| PC with RTX 5060, 8 GB VRAM | 16 GB RAM, 1 TB storage | $1,050 |
| PC with RTX 5060, 8 GB VRAM | 32 GB RAM, 1 TB storage | $1,250 |
| PC with RTX 5060 Ti, 16 GB VRAM | 32 GB RAM | $1,700 |
| Mac mini with M6 | 16 GB unified memory | $799 |
| Mac mini with M5 Pro | 24 GB unified memory | $1,599 |

For workloads that depend on CUDA, favor a compatible NVIDIA prebuilt. Increasing system RAM from 16 GB to 32 GB leaves the RTX 5060's 8 GB of VRAM unchanged. For a Mac, identify every CUDA-dependent step and measure a supported alternative on representative inputs. Compare output quality, end-to-end delay and memory use under concurrent load before claiming parity.

### A starter kit to qualify

All three entries are candidates. None has passed the combined hardware test. Keep any suitable hardware the household already has.

| Candidate | First qualification step |
|---|---|
| Boost Mobile TCL K33 5G, Walmart item 16956323029 | Qualify an available unit against the Wi-Fi and sustained-use checklist above. No purchase recommendation. |
| EMEET M0 Plus conference speakerphone | Compare near and far speech, double-talk, echo during playback and recovery after reconnecting the actual USB or Bluetooth route. |
| Entry-level Yeyian prebuilt with RTX 5060 | Confirm the exact SKU, manufacturer warranty, installed RAM, VRAM and storage. Run the intended workloads together and record sustained latency and headroom. |

The independent beta installer should start with the clean enrollment proof on its own host and origin, record configuration differences without secrets, and distinguish browser-reported capabilities from measured hardware behavior. See [platform evidence](docs/PLATFORMS.md).

## Local trial

Run from the repository root. Use Node 24 and Python 3.12 including SQLite. The server and tests select `python` on Windows and `python3` on Linux and macOS. Set `PYTHON` to override the executable. No npm install, companion account, cloud AI key, native driver, FFmpeg or GPU is required for enrollment.

```sh
node tools/doctor.mjs
node tests/clean-install.mjs
node tools/service.mjs --preview --harness
```

For machine-readable prerequisite and release checks run `node tools/doctor.mjs --json`. The check reads the local release and version information. It does not read existing home state, contact a controller, open media or install software. Windows and a clean Ubuntu 24.04 environment under WSL passed this path. Verify the user's actual target separately.

Open the printed loopback URL on the same computer. Try **Pair device â†’ Microphone â†’ Read QR â†’ Approve**. Open **More â†’ housebot harness â†’ Devices**. Change an optional room hint from either app. The QR belongs to a disposable sample device. Stop with Ctrl+C. Preview has generated authenticated contexts and must stay private.

## Install the media provider

The normal fresh-home profile includes media. Use a dedicated virtual environment outside the release, together with persistent private storage for original scans and the reconstruction workspace. The initial CPU path uses one configured worker thread and disables CUDA. For continuous use, test the actual workload on the intended host. The preview and enrollment checks above use no media libraries.

After the owner approves installation, use these commands from the checkout. On Ubuntu use a Python 3.12 installation with venv support. Use the actual dedicated service account. Substitute a path the account owns.

```sh
python3 -m venv ../housebot-media
MEDIA_PYTHON="$(cd ../housebot-media && pwd)/bin/python"
"$MEDIA_PYTHON" -m pip install --only-binary=:all: -r services/scan/requirements.txt
node tools/doctor.mjs --media-python "$MEDIA_PYTHON"
```

In Windows PowerShell the equivalent is

```powershell
python -m venv ..\housebot-media
$MediaPython = (Resolve-Path ..\housebot-media\Scripts\python.exe).Path
& $MediaPython -m pip install --only-binary=:all: -r services/scan/requirements.txt
node tools/doctor.mjs --media-python $MediaPython
```

The report must identify the media profile and load PyAV, OpenCV, NumPy, Pillow, SciPy and PyCOLMAP. If the chosen platform has no compatible wheels, identify that specific limitation. Do not claim the enrollment check passed the media requirement. No external model API or downloadable weights are needed for this path.

## Create an independent home

Use a new, private directory outside the checkout. A one-computer developer trial can use `http://127.0.0.1:8080` with a free port. A phone on a different machine needs an HTTPS name. Its own loopback address will not reach the server.

1. For a remote setup, choose one persistent host with Node 24 and Python 3.12 including SQLite. Confirm pricing and access. The [systemd example](deploy/housebot.service.example) assumes a Linux service account, an application in `/opt/housebot` and private writable data under `/var/lib/housebot`. Adjust paths to the approved installation. This is a deployment template. Public DNS, certificates and Linux hosting have not been tested here.
2. Choose a name the user controls. With permission, set its A record to the host and use AAAA only for a reachable IPv6 address. Confirm DNS externally. Keep Node bound to loopback and use a trusted HTTPS reverse proxy for the entire origin including `/api/`. A typical Caddy host needs ports 80 and 443 for HTTP validation, redirection and HTTPS. Preserve the Origin header.
3. Set the bare name and internal port in the proxy's environment as `HOUSEBOT_DOMAIN` and `HOUSEBOT_PORT` or fill the two fields in [the Caddy example](deploy/Caddyfile.example). Check the combined configuration before applying it. Use a new site definition, leaving other sites intact.
4. Run the following as the dedicated service account in a private terminal. Substitute the chosen HTTPS origin without a trailing slash, data path and free internal port. For a local proof without a domain run `node tests/clean-install.mjs`.

```sh
export PYTHON=python3
node tools/bootstrap.mjs --data /var/lib/housebot --origin https://home.example.org --port 8080 --media-python "$MEDIA_PYTHON"
node tools/service.mjs --data /var/lib/housebot --owner-qr
```

Use the selected absolute media Python path on every host. The executable is saved in the private configuration. Omit the media flag only for the enrollment pilot. To upgrade an existing pilot, add the `media` object shown in [media setup](docs/MEDIA.md) to its external configuration and restart the same home. Never initialize over its grants.

Bootstrap creates `home.json`, `identity.json` and `grants.json`. It uses fresh local key material and the existing issuer. It refuses to replace an existing configuration. The endpoint table `endpoints.sqlite` appears at first registration. Restrict the home directory to the service account. Windows installations use their account filesystem permissions. Keep this directory private and outside Git. The only editable home configuration is [home.json](examples/home.example.json).

### Pair the first owner

Confirm the server name opens with a trusted certificate on the phone. Display the terminal QR privately on a screen. Scan it with the phone's normal camera and open the link in the browser profile the person intends to use. The existing one-time owner invitation ends on use, after two minutes or on process exit. No token entry is needed. Avoid service logs and terminal recording when showing the invitation. If needed, start the same home once with `--owner-qr` during an agreed maintenance window. Run only one instance.

### Scan the room on the owner phone

1. Open **Room â†’ Open room capture**. This is the original room recorder. Recording starts only after **Start capture** and browser permission. Motion and orientation can help match views. Microphone and calibration chirps are optional. Keep the tab in front.
2. Walk slowly, overlapping viewpoints and revisiting the starting area. Move between viewpoints to get parallax. Stop and save. Keep the page open until the home server confirms the transfer. A saved video is not a successful map.
3. Close the capture sheet to see indexing, feature extraction, matching and reconstruction. A successful pass shows the actual sparse point cloud, registered view count and reprojection error. Scale and floor alignment are unknown until independently verified. A failed or incomplete scan never supplies a verified pose. Revisit **More â†’ Room scan** for additional passes.
4. A household without a suitable phone can choose **Pair without waiting**. Registration and input measurements work before mapping. Existing Station households keep their current map and can open **More â†’ Room scan** independently.

### Pair fixed cameras, microphones and other devices

Open the home's `/device/` route on the other screen. It displays a QR without using a camera. With either authorized phone app tap **Pair device**, scan, match the displayed tag and approve. On that screen, name the device and select the available capabilities. Leave the optional room hint blank if desired. Choose **Finish setup**. The same durable device appears under **Devices** in each app.

Registration never starts recording. On each paired screen choose the actual browser input and use **Start camera** or **Start microphone**. Keep that page visible and check the first receipt. Open **More â†’ Input health** on the owner phone. Confirm a fresh JPEG, the correct dimensions or an actual native PCM rate and RMS measurement. **Cameras** shows the latest sampled image. Stop each input and verify its live receipt and preview clear. A basic registration without these checks is only enrollment.

The system uses image evidence to place cameras against the initial map. A failed match, expired frame, moved camera, or lack of an initial map leaves its current position unknown. Continue sampling or scan again if a viewpoint is missing. The room hint is never a transform. New scans produce separate reconstruction candidates. Continuous camera refitting is implemented. Automatic promotion and multi-scan map fusion remain separate acceptance work.

### Normal service

The installed browser uses the same local font and cuboid icon for both apps. Add each intended app to the home screen from its own route. Ensure the paired profile is still present when opening the standalone app. Physical iOS and Android installation and storage behavior remain release checks.

After successful setup, close the foreground process before switching to the OS-managed instance with the same data directory. Omit `--owner-qr` for routine starts. Verify the original browser and device resume. To enable the second app, set `harness` to true in the external home configuration and restart the same service. This exposes shared device controls at `/harness/` in the same browser profile. Execution and receiver rights are separate. Harness-host board linking is currently exercised only by the disposable fixture.

### Add the optional workspace

The owner's coding agent should run `node tests/harness-install.mjs` from a full release before enabling the workspace. This creates an independent temporary home, verifies that sensor credentials cannot use the workspace and checks that enabling and disabling it preserves all existing grants. A home-only test export intentionally omits these modules.

With permission, change only the external home configuration's `harness` field to true and restart this service using the same data directory. Open **More â†’ housebot harness**. Create a local project, add a non-sensitive text file, link a task and check that both survive a reload. Set preferences under **More â†’ Settings**. A connected controller also provides read-only **System health** there. Use **Agents â†’ New track** or **More â†’ Tracks** to organize linked work without starting a model. Back up the entire private home directory together, including the new workspace key and databases. Disabling the app preserves these files.

Local notes, projects, the task board and the schedule queue work without a connected model. Agents are never contacted merely by assigning a task or saving a schedule. See [the workspace guide and functional audit](docs/HARNESS.md) for storage, user actions and precise remaining gaps.

### Connect an existing provider

If the operator already has an authorized Station, intercom host or harness controller, follow [provider setup and test boundaries](docs/PROVIDERS.md). This optional integration reads an existing service on the same host. It is independent of the portable capture and mapping path. The browser uses the paired home session. No service address or key is entered on a phone. A home with no provider continues to support enrollment and device inventory. Homes with their own configured paired relay and publisher can [build the guest portal from public source](docs/GUEST-SETUP.md), using only their own external private configuration.

## Add remote guest access to an independent home

Use [first relay and guest setup](docs/GUEST-SETUP.md) if the owner wants the original signed remote guest portal. It is a separate profile from the browser-first enrollment/media service. The current desktop signer uses the intended Windows account’s protected identity; a new household creates its own identity and first signed receiver, not another home’s credentials or release. A Mac/Linux enrollment/media host does not need this desktop signer. Explain the reachable HTTPS name and persistent relay hosting costs, obtain the owner’s approval, and verify the real paired publisher and its capabilities before proposing a real guest invitation.

## Recovery

- For an expired code refresh the target screen. Confirm the same HTTPS origin, working clocks and phone camera permission. Keep the original browser profile.
- An interrupted device setup can be resumed at `/device/`. The grant is saved before registration. Check Python and data-directory permissions.
- If the paired identity unexpectedly changes, check the data directory, browser storage and origin before proceeding. Keys cannot be transferred automatically across origins.
- Stop a new pilot to take it offline. Preserve its complete private data directory while stopped. Confirm before changing routes or providers. For an existing home use [the migration guide](docs/MIGRATION.md).

## Release gates

Before recommending a release to other homes, have an independent installer start from a repository link with their coding agent and a clean user environment. Verify checkout, prerequisites, fresh state, owner enrollment, a second device, optional workspace, restart and upgrade recovery without relying on the original installation. Check physical behavior using hardware already available. The isolated Windows export, clean Ubuntu-on-WSL run and browser tests are repeatable checks on the development machine. They do not replace the independent installation, physical-device or public HTTPS checks.

## Keep a customized home up to date

Have the owner's agent keep the maintained release directory unchanged. Put home configuration and runtime state in the chosen private directory. Keep local adapter projects, lockfiles, services and hardware notes in neighboring directories under the user's control. The stock server has no automatic plugin discovery. Attach an adapter only through a supported contract. See [extension boundaries](docs/PLATFORMS.md).

Before upgrading, have the agent compare the new release to the installed one, check any adapter and data format changes, stage the replacement separately and run the local proof. Back up private state consistently, stop only the process being replaced, then start its replacement against the same home. Check existing device IDs, roles, endpoints and capabilities. For rollback use the previous release and restore a matching backup if the data format changed. Never regenerate the identity as part of a normal upgrade.
