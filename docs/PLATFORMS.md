# Capabilities, support and placement

A user needs a coding agent for administration. Ordinary home operation does not require a resident model, paid agent request, agent board, particular GPU, robot, Pi, phone brand or second computer.

## What has actually run

| Function | Implementation and evidence | Support boundary |
|---|---|---|
| Enrollment and private storage | Node 24.19, Python 3.12.3 with SQLite, Windows, fresh loopback state | Independently verified. Single-server Linux, systemd and HTTPS proxy files are templates. |
| Owner phone and screen | Chromium browser contexts. DOM, Web Crypto, IndexedDB, mediaDevices, canvas, jsQR | Generated QR pixels, simulated camera and a camera-less target tested. Physical iOS, browser permissions on real devices and public HTTPS remain unverified. |
| Browser endpoints | Original sensor producer, worklet, encrypted frames and ingress validation under the paired viewer | Sampled camera preview, validated native PCM, input receipts, OpenCV image measurements and camera localization. Hardware operation still requires physical tests. |
| Initial map | Existing phone recorder and indexer, CPU PyCOLMAP and OpenCV camera localization | A public multi-view sequence reconstructed through the browser. See [media proof](MEDIA.md). Unscaled, no automatic metric floor. |
| Optional board host | Native Node SQLite fixture and original board enrollment handlers | Tested invite, claim and application-level role separation. Live receiver, full access, chat and models remain separate. |
| Clocks | FFmpeg raw NUT, PyAV and existing observation normalization. Optional native Windows QPC and precise UTC | Sixty generated frames on Windows. No cross-host or physical exposure synchronization claim. Browser monotonic time is independent. |
| Room and calls | Existing measured-room, camera, intercom playback and worklet modules in packages/media | Integration candidates. Measured-room rendering needs an approved Three.js and Spark module mapping. Current preview shows generated geometry and simulated controls. |
| Robotics metadata | Native lifecycle DDS adapter under integrations/ros2 | Opt-in upstream candidate for a ROS client. Requires the native rclpy and std_msgs environment. No DDS service starts. |
| Specialized compute | Existing native GPU pose, mapping and Apple acceleration | Current installation only. Choose existing libraries and measured hardware. No generic performance claim. |

## Browser first

`packages/devices/browser/discovery.mjs` uses the browser inventory. It does not request a stream. The actual user selects which capabilities to register. Distinct same-kind endpoints are offered separately. Browser device IDs stay local. The slot keys identify the chosen channels within that profile. A browser may reorder or hide devices after reconnect or permission changes. Recheck physical association before using a changed input for calibration. The original ingest takes up to eight descriptors per call. The adapter submits multiple batches. A partial registration can be retried against the same stable keys.

The grant row is the enrollment authority. Browser source receipts are the authority for media verification. A service should use the advertised endpoint kind and its measured readiness, then request the appropriate typed operation. A microphone reading, a computed event, a stored graph claim and a device's acknowledgment have distinct provenance.

## Placement and screenless equipment

- A music input, decoder, playback sink and controller are separate capabilities. Current music selection uses `control/music-control.mjs`. Speaker transport and output grouping have their own implementations. An authorized PC or another compatible browser endpoint can be chosen where it supplies the verified source and output contract. Today's host label is never the capability type. The new installer does not yet deploy a music service.
- The existing Pico lighting implementation uses a programmed microcontroller, a specific USB serial device and pin assignment. Reuse its physical USB/firmware provisioning through its current controller. The Pi-side wrapper and SSH machine configuration are installation details. Do not offer a generic Windows or BLE lighting adapter without a hardware test.
- Existing Open GoPro links need their supported camera pairing and network provisioning. `cohn_reconnect_ble.py` reconnects a provisioned camera. It does not provision a new camera. The Windows microphone and speaker use OS audio devices, existing native capture and playback references, and existing authenticated receiver setup for remote inputs.
- Screenless endpoints use their controller or vendor workflow. Link the resulting identity to the home when the adapter supports it. Only a screen running the enrollment client should show a QR.

## Adding hardware without forking the home

Keep an external home directory, a separately versioned local adapter project, and a stock release. Have the owner's agent maintain the local project's lockfile, OS service definition, device-specific mapping and tests independently. No executable adapter is automatically loaded from a user's data directory.

Use the existing descriptors under `examples/capabilities` for events, actions and units. Define the exact supported platform, initialization, clock domains, failure signal, service manager and measured resource needs as in `examples/worker.example.json`. For an additional device class, inject its scoped provisioning route into the installed authority and wire it to the verified existing device-specific operation. Preserve the viewer ID across renewals. UI code consumes the registry projection. No second device list or alternate setup code per app.

Use browser APIs when they provide the required stream, timing and output behavior. Put OS-specific acquisition, physical I/O, precise clocks and hardware acceleration in a small native adapter with explicit capability requirements. Keep expensive models and hardware drivers away from the interactive paths. Existing OS managers own lifecycle and restart. Test a representative fixture before proposing new hardware support.

## Future direction

housebot.social is a proposed versioned common protocol between independently hosted homes. It is outside this release. There is no federation, provisioning, shared account, service or network dependency for it.
