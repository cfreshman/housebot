# housebot

Bring a capable coding agent such as Codex to administer the home. A spare phone, laptop or screen with a microphone can be useful without a GPU or an always-on local agent host.

**Give your coding agent the repository link and ask “Set this up for me and tell me what I need.”** Start with the [setup guide](../SETUP.md). [llms.txt](../llms.txt) directs agents to the same guide.

## Moving an existing installation

For the current home, use the [assembly and rollback runbook](CUTOVER.md) and [component map](MIGRATION.md). The unified checkout includes the existing clients, sensing, media, Station, desktop, relay and agent providers in `modules/`. Build an isolated installation with `python -B tools/assemble.py build ../housebot-stage`. The historical import paths are generated from one source index. No live services start during assembly.

## What runs here

Start with the owner phone, scan the room, then pair the available fixed devices. The media profile runs the original browser recorder, a CPU reconstruction pipeline, camera registration and sampled JPEG and PCM ingestion on a fresh host. A physical transform is never an onboarding field. [Independent media setup](MEDIA.md) describes the evidence and exact limitations. [Existing provider setup](PROVIDERS.md) describes optional connections to a current installation.

- **housebot** is the main home app. Pairing works with the harness absent.
- **housebot harness** is the optional agent workspace. Projects, the task board, drafts, conversations, spatial notes, schedules and settings persist in an installed home. Both apps use the same enrollment service and UI components. The computer fixture exercises the original board invite and claim routes.
- Preview uses generated records. Installed mode reads authorized providers and keeps real media and call control separate. Capture from a paired browser is opt-in. Existing acquisition owners remain independent.

With Node 24 and Python 3.12 on the path, check the release with `node tools/doctor.mjs`. For a local trial, run `node tools/service.mjs --preview --harness`. Open the loopback URL it prints. Omit `--harness` for home only.

| Goal | Guide |
|---|---|
| Install a new home | [SETUP.md](../SETUP.md) |
| Understand enrollment | [Pairing](PAIRING.md) |
| Use the optional workspace and check remaining parity | [Harness workflows](HARNESS.md) |
| Connect Station, intercom and roster | [Providers](PROVIDERS.md) |
| Pick an adapter | [Capabilities and placement](PLATFORMS.md) |
| Review the redesign | [Interface](INTERFACE.md) |
| Move an existing installation | [Source map](MIGRATION.md) and [assembly, cutover and rollback](CUTOVER.md) |
| Reproduce tests | [Verification](VERIFICATION.md) |
| Develop the project | [AGENTS.md](../AGENTS.md) |

No release has been published. The QR components retain original notices. The combined project and optional upstream packages still need a distribution licensing review.
