# Enrolled native room composition offload

The completed-scan watcher can queue a typed native room composition on the
existing enrolled calibration worker when the local native temporal detector
defers for measured resource availability. It uses the same existing mTLS
connection, scheduling and camera job ordering. No new listener, remote shell,
arbitrary executable input or credential is introduced.

## Lifecycle

- The mapper registers the latest calibrated measured surface and preserves the
  exact earlier accepted map pointer. The existing calibrated depth exporter
  prepares geometry/ray endpoints without starting another WSL detector.
- A per-scan durable job declares the source job, calibrated depth, candidate
  frame, current surface, exact historical mesh and transform, prior receipt,
  conservative observation upper bound, and fixed native executable digest.
  Only derived geometry and the required provenance files are transferred.
- The existing coordinator offers one typed job using the enrolled channel when
  no camera calibration needs service. Input and return are streamed by exact
  byte count and SHA-256, with standard Content-Digest for the return. Existing
  camera retrieve/pair contracts remain unchanged.
- The existing enrolled worker calls the fixed local native provider. Native
  Khronos classifies the historical surface; ChangeMerger removes absent and
  duplicate persistent historical candidate vertices, retains native
  unobserved coverage, and appends the current native measured surface.
- An expired scheduled transport window retains the same job identity. A
  completed native result is cached on the worker, so the next offer returns
  the same result without another native compute. A returned archive is
  verified and imported as immutable candidate evidence. The existing
  completed-scan watcher chooses only the exact current/prior provenance,
  advances authority through its normal path, and refreshes the existing
  current map preview. A replay of an already accepted scan does not modify
  the accepted pointer.

## Verified real saved scan roundtrip

A fully recent captured scan was replayed against its verified earlier measured
historical seed. The exact 38,143,729-byte derived input traversed the existing
scheduled enrolled channel; native QEM preparation used 82.15 seconds under
the worker and native M36 detection used 23.756 seconds. The first existing
transport window expired; the same job was reoffered and the cached
7,874,832-byte result returned on the next existing scheduled opportunity.
The accepted map was unchanged.

The output is byte-identical to the independently accepted previous native
composition: 338,931 vertices, 409,937 triangles, including 21,986 retained
native-unobserved historical vertices. The replay result remained candidate-only.
The coordinator subsequently returned to normal camera idle behavior.

Disposable regression tests cover the existing camera protocol, typed streaming
and digest verification, same-job recovery, candidate import and authority
preservation, plus the deployed watcher's isolated resource-deferred queue
selection. A physical future scan is not simulated or reported as complete.

The enrolled provider is enabled only after the real roundtrip validates its
fixed native executable and returned evidence. Its private configured source,
actual scan receipts and native output artifacts remain in local deployment
state. Future measured local resource deferrals use this existing provider
automatically.
