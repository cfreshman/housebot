# On-demand video object mask history
Use `sense_history` with kind `object-mask-propagation`, an existing retained
video `artifactId`, and an existing original detector mask
`exampleArtifactId` from one exact exposure of that video. A local EfficientTAM
child propagates the seed through subsequent comparable source-clock images.
The result is an immutable image-space mask history with source image digests,
presentation-clock coordinates, and, when available, agreement with existing
ByteTrack detector masks from that exact track. This is a derived prediction,
not a new detector observation, object identity, unobserved path or 3D position.
It neither changes the default detector/ByteTrack path nor starts a resident
model/service.

## Install the optional local provider
Use an existing compatible Python environment (PyTorch >=2.5.1, torchvision
>=0.20.1, NumPy, Pillow, tqdm, Hydra 1.3.2, iopath 0.1.10 and huggingface-hub).
The official Apache-2.0 upstream [EfficientTAM](https://github.com/yformer/EfficientTAM)
revision is `abcd061ebd3cc6e7527d152d75b890126aaa53f6`. Place its
`efficient_track_anything` package and LICENSE in a local model/dependency
directory, rather than changing the core sensory Python runtime. The official
`efficienttam_ti_512x512.pt` checkpoint is
[here](https://huggingface.co/yunyangx/efficient-track-anything/resolve/main/efficienttam_ti_512x512.pt).
Verify size 71,620,052 bytes and SHA-256
`7d4d652a465f0081391050932f45d8a66768ccc99c8ea393ce8a5927e83f3b9b`
against the upstream LFS metadata. Add the local installation's
`efficienttam-provider.json` under the existing Housebot state directory with
absolute paths to the compatible Python interpreter and model directory:
```json
{"python":"/path/to/compatible/python","runtimeRoot":"/path/to/efficienttam","device":"cpu"}
```
Use the appropriate tested native device, e.g. CUDA when available. The child
runs offline, uses only locally retained authorized frames and exits after the
request. Missing local dependencies are reported unavailable. No new network
endpoint or model service is needed.

## Regression
The ordinary neutral source suite verifies exact mapping and compatibility
with existing acoustic and ByteTrack history methods. To additionally exercise
the real native child, assemble a normal source tree, use the compatible runtime
and the public upstream checkout (including its notebook example images), then
run `tests/efficienttam-history-native.py --upstream <upstream-checkout> --runtime <local-runtime-root>`
with `PYTHONPATH` set to the assembled Housebot question-loop stage. The test
creates a disposable SQLite workspace, uses public example frames only, checks
actual propagated masks and existing detector agreement, exact epoch/source
lineage, and cached reuse. It publishes no world geometry.
