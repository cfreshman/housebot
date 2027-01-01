# Windows native echo-cancellation dependencies and packaging

The portable source runs the physical microphone and render reference adapters from the assembled platform tree. Native build assets are not inferred merely because their Python source was copied.

## SpeexDSP (required for native adaptive cancellation)

- Use upstream SpeexDSP **1.2.1** (the existing native binding's pinned version), built as an x64 shared library for the Windows x64 wake runtime. The existing explicit CMake build recipe uses the upstream SpeexDSP sources and Windows export definition; the expected runtime filename is `libspeexdsp.dll`.
- Place the explicitly verified native artifact in the existing assembled relative location `turtle-hares/work/aec-speexdsp-build/build/Release/libspeexdsp.dll`. A clean installation must build or supply this package as part of normal native dependency preparation, not assume a historical development tree or copy an entire work directory.
- Verify the selected artifact against its own reviewed build SHA-256 and PE x64 architecture, load it with the existing wake runtime, and verify the six required exports: `speex_echo_state_init`, `speex_echo_state_init_mc`, `speex_echo_ctl`, `speex_echo_state_reset`, `speex_echo_state_destroy`, `speex_echo_cancellation`. Check native multichannel state initialization and the 16 kHz control with generated zero-only PCM (no endpoint opened).
- Compiler-specific binary hashes can differ; the installation must pin the actual reviewed artifact, rather than reusing another installation's binary hash as a universal requirement. Missing/broken library is a real prerequisite failure, not a reason to substitute raw microphone audio as verified cancellation.

## Windows physical playback reference

- Use the existing native source `modules/native/WindowsPlaybackReference-parent-lease-candidate/Program.cs` with the existing .NET 9 project. Build Release x64. The versioned installed runtime bundle includes exactly `WindowsPlaybackReference.exe`, `WindowsPlaybackReference.dll`, `WindowsPlaybackReference.deps.json` and `WindowsPlaybackReference.runtimeconfig.json`.
- Install the versioned bundle under `turtle-hares/work/WindowsPlaybackReference-idle-v1/bin/Release/net9.0/`, retaining the older provider as the legacy fallback when the new compiled bundle is absent. Pin the source and four output hashes in the installation receipt.
- Run the native generated selftest before installation; it exercises float/PCM conversion and active/idle/active interval transitions without opening a device. The native provider binds the same enrolled render endpoint and existing parent lifetime lease. It emits ordinary real WASAPI packets plus a separately typed idle observation/revocation control record. This is not synthetic silence and does not advance PCM/sample counters. The Python source, native control protocol and group coverage component must be deployed as one compatible set.
- A complete standard session watcher uses initial enumeration and creation/state/disconnect notifications; the exact capture-only helper is excluded from render activity, not other sessions. Keep all enrolled physical render endpoints. A missing, stale or active observation must not claim idle coverage.
- Jarvis may wait briefly for the next actual same-frame idle observation only outside active intercom and remote voice; the existing realtime path remains nonwaiting. Do not extrapolate idle or invent samples. The current waiting budget is two native 20 ms observation cadences, with existing capture timestamps and same-frame eligibility.
- Use scoped reversible native asset installation and exact mapped source transactions, retaining the prior files on failure. Source-only tests, generated native checks and physical endpoint metadata are distinct from actual user recognition acceptance.

This note documents the portable package inputs and runtime contract. The normal source assembly, explicit first-install asset preparation from already verified official native build outputs, generated selftests and independent assembly verification have been exercised in a disposable Windows installation. A fresh upstream compilation on an independent Windows host remains unverified; do not describe the fixture as fresh compilation or physical endpoint acceptance.
## Reproducible build inputs and commands (Windows x64)

Download the official [SpeexDSP 1.2.1 source release](https://ftp.osuosl.org/pub/xiph/releases/speex/speexdsp-1.2.1.tar.gz) and verify the release against the upstream distribution. Extract it into an explicit build-input directory. Use a Visual Studio x64 C toolchain, CMake, and .NET 9 SDK. All paths below are local installation choices, not repository defaults.

```powershell
cmake -S modules/native/speexdsp -B <speex-build> -A x64 -DSPEEX=<extracted-source>
cmake --build <speex-build> --config Release
dotnet build <assembled-root>/turtle-hares/work/WindowsPlaybackReference-parent-lease-candidate/WindowsPlaybackReference.csproj -c Release -p:PlatformTarget=x64 -r win-x64 --self-contained false -o <reference-build>
<reference-build>/WindowsPlaybackReference.exe selftest
```

For an already active/private existing installation use the existing explicit local assembly installers `tools/native-speex-dependency.py --help` and `tools/native-idle-bundle.py --help`; both support check/install/rollback with exact hashes and normal component release locking. These installers require an existing private assembled installation, not a public checkout. Provide the exact assembly scheduler source directory from that installation; do not reuse another installation's receipt. The idle bundle manifest is a JSON object containing `relative` (the versioned runtime path above, without a trailing slash), `sourceSha` (SHA-256 of the exact native Program.cs used to build), and `files` (each of the four exact output names mapped to its SHA-256). Hash the actual manifest too. Verify both generated selftests before enabling physical playback-reference processing.


## Fresh installation preparation (before any service launch)

1. Run the normal source assembly build into a new external staging directory (see SETUP.md). It can include explicit private installation values, but must not be a legacy existing-path migration.
2. Build the official inputs above in external build directories. Compute the actual SHA-256 of the Speex DLL. Create the explicit reference manifest described above from the assembled Program.cs and the four actual named build outputs. Compute the manifest's SHA-256. Supply lowercase digests.
3. From the source checkout run the documented check, then prepare, with the same exact inputs:

```powershell
python tools/prepare-native-audio.py check --stage $Assembly --speex-dll $SpeexDll --speex-sha $SpeexSha --reference-build $ReferenceBuild --reference-manifest $ReferenceManifest --reference-manifest-sha $ReferenceManifestSha
python tools/prepare-native-audio.py prepare --stage $Assembly --speex-dll $SpeexDll --speex-sha $SpeexSha --reference-build $ReferenceBuild --reference-manifest $ReferenceManifest --reference-manifest-sha $ReferenceManifestSha
python tools/assemble.py verify $Assembly
```

The first-install command checks the existing normal inert assembly receipt, assembled native reference source digest, artifact digests, native x64 ABI and generated-only selftests. It installs only the five absent assets and records their digests in that assembly receipt. Normal verification checks those digests and the reference source. No package is downloaded, existing asset overwritten, private history imported, device opened or service launched. A missing native package remains an explicit prerequisite for native Windows echo cancellation, not a reason to manufacture clean audio. Use the existing private-runtime operators above for upgrades, not this factory preparation command. The enrollment-only profile does not require this native Windows package.
