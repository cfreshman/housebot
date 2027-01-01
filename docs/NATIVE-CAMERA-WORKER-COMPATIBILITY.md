# New camera localization and optional enrolled worker compatibility

The existing coordinator can rerank a **first-time, unregistered** camera when a
previously ranked query has an independently witnessed new raster size or capture
stream epoch. It uses the existing two-distinct-frame fresh query bundle and
native reference retrieval. An already registered camera or its calibration is
not invalidated by this change. A missing or mismatched source remains deferred;
no candidate is promoted without existing independent geometry and render gates.

## Optional worker adapter patches

The public tree contains the coordinator and its typed enrolled transport, not
a complete portable installation of the separate native calibration worker. The
following source patches document the exact reviewed changes for that existing
worker, alongside the earlier room-composition adapter patch:

- `modules/sensors/native-camera/auto_offload_worker_guard_telemetry.patch`
  retains only declared numerical health measurements and guard outcome reasons
  from the existing pair wrapper, not matcher output or arbitrary child text.
- `modules/sensors/native-camera/run_guarded_independent_telemetry.patch`
  reports reasons for the existing resource guard, leaving its prior limits and
  process scope unchanged.
- `modules/sensors/native-camera/learned_pair_independent_fresh_query.patch`
  selects an explicit fresh query before looking for a legacy cached query.
  Verification of source, frame, content digest, depth and reference stays intact.

These are optional compatibility patches against the previously enrolled native
worker, **not** a clean worker installer or an enrollment mechanism. Review the
exact local adapter version and ordinary lifecycle first; they are not applied
by repository assembly. No sensor stream, address, private cache path, enrollment
configuration, weights or worker credential is distributed in this source scope.
A new worker installation still requires an independently supported platform,
provider dependency installation, ordinary enrollment and compatible lifecycle.

## Regression checks

`node tools/test.mjs` includes generated coordinator reranking and the optional
worker's guard and explicit fresh-query regression excerpts. All inputs are
neutral; process and model calls are replaced with their test interfaces. The
matcher test reaches the native model boundary without claiming inference or
camera localization.

For the optional pure-resize geometry regression, run
`python -B tests/native-camera-worker-resize.py` in a suitable existing Python
environment containing the standard NumPy, OpenCV and SciPy packages. It uses
only generated synthetic 3D points, calibrated projection and the existing
native held-out geometry functions. It demonstrates the expected constrained
pure resize case, not a physical camera pose, crop, lens change, or actual scene
calibration. A real camera remains unlocalized until independently verified.
