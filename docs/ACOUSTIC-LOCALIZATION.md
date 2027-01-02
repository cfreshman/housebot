# Existing sound-history acoustic localization
Scope: two existing mapped source changes and two new mapped H Python modules:
- modules/intelligence/sensory-tools.cjs → T/HousebotConversation/sensory-tools.cjs
- modules/world/question-loop/history_sensor.py → H/research/question-loop-stage/history_sensor.py
- modules/world/question-loop/acoustic_history.py → H/research/question-loop-stage/acoustic_history.py
- modules/world/question-loop/acoustic_localization.py → H/research/question-loop-stage/acoustic_localization.py

Use the existing authenticated `sense_history` tool with
`{kind:'acoustic-localization',nativeArtifactIds:[...]}`, selecting original
artifact IDs from native-samples. No new listener, source permission, capture,
raw output, map write, or persistent worker. Current devices honestly return
unavailable using metadata before loading optional Pyroomacoustics/SciPy.
Future observation producer supplies the actual existing
`pcm_observation.captureTime` independent physical capture interval, one
common clock domain, calibration ID and uncertainty. Existing browser source
data explicitly has captureTime=None; current PortAudio clock rate evidence
does not bound ADC phase; native Mac sample hostTime doesn't establish
cross-device capture clock. Existing source duplication metadata does not
establish physical array geometry. Camera pose cannot substitute for a mic
position without a measured attachment transform.

A compatible artifact must supply original source samples and bounded
physical capture intervals. The existing archive resolver enforces source
authority, exact digest, epoch and format. Standard retrospective low-pass
anti-alias and cubic spline evaluation map mixed native source clocks onto the
common sample grid; official pyroomacoustics 0.11.1 GCC-PHAT then returns
relative-arrival hypotheses. The true 16/48k mixed-clock generated fixture
through the actual neutral native history registration, archive and route
returned max TDOA error 25 microseconds. No qualified metric grid provider
currently exists. The same algorithm function accepts an internal trusted
metric provider with per-artifact same-frame mic positions and current
finite metric candidate grid, executes the official near-field SRP kernel
using explicitly correct near-field ModeVector (upstream DOA constructor
fails to forward mode and GridSphere normalizes metric coordinates), never
accepts caller-supplied geometry, and returns only a sampled position
hypothesis. Generated five-mic 7600 candidate fixture exact on-grid
localization; max pairwise TDOA error 35.05 microseconds.

Optional runtime dependency: pyroomacoustics==0.11.1, NumPy, SciPy; actual
Linux Python 3.12 native wheel verified. Do not install on a busy host
until genuine compatible observations exist and normal dependency setup is
authorized. Missing provider packages cause an explicit unavailable result
only for qualifying selections. No library binaries or data in this archive.

Automatic future calibration: independent physical ADC timing witness and
metric mic placement. Published passive joint calibration exists (e.g.
Reverberation-Robust Self-Calibration and Synchronization of Distributed
Microphone Arrays, Sensors 2024, https://doi.org/10.3390/s24010114),
but requires independent actual array geometry/observations; Hybrid TDOA
SLAM (https://github.com/AISLAB-sustech/Hybrid-TDOA-Calib) requires
moving sound source odometry, and cannot infer from current camera
identities or unqualified clocks alone. No manual room measurement requirement.

Tests from the repository root (new inert assembly, no current home data):
```sh
python -B tests/acoustic-history-source.py
python tools/assemble.py build /path/to/new-neutral-assembly
python tools/assemble.py verify /path/to/new-neutral-assembly
# In an isolated analysis environment with pyroomacoustics==0.11.1, NumPy and SciPy:
python -B tests/acoustic-history.py /path/to/new-neutral-assembly
python -B tests/acoustic-localization.py
```
The default test suite checks source and mapping without optional dependencies.
The optional generated native tests exercise the actual archive/history route and
upstream algorithm; neither needs a real room, device permissions, or recorded speech.
