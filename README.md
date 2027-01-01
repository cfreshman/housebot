<img src="housebot-wordmark.png" alt="housebot" width="550" />

A self-hosted, open-source smart home built from the devices you already own. Housebot combines live cameras, room mapping, audio, device control and an agent-accessible model of your home.

## Get started

Give this repository to **Codex or another capable coding agent** and ask:

> Set up housebot for me. Tell me what hardware, accounts and hosting I need.

Your agent will inspect the repository and your equipment, explain the required setup and costs, and guide you through installation. Start with [SETUP.md](SETUP.md).

The portable enrollment, room capture and browser sensor profile can be installed independently. The original remote guest service also needs a paired desktop publisher and a signed relay release; its current first-release signing backend is Windows. See [guest setup](docs/GUEST-SETUP.md) for that separate path.

## What you need

- **A home computer.** An always-on desktop with a supported GPU is recommended for the full perception stack.
- **Two camera devices.** Reuse phones, tablets, laptops or webcams with overlapping views. Microphones and displays can also join independently.
- **A microphone.** A conference microphone is recommended for room-wide conversation.
- **A reachable HTTPS address.** Use an existing server or a cloud server with a domain or subdomain for remote access.
- **A coding agent.** Codex or equivalent for setup, configuration, troubleshooting and upgrades.

## Set up your home

1. Pair your phone.
2. Scan the room to create an initial 3D map.
3. Pair fixed cameras, microphones and displays by scanning their QR codes.
4. Let housebot process sensor data and refine the room model.

## Apps

- **housebot** — live room map, camera feeds, intercom, and paired devices.
- **housebot harness** — optional workspace for managing coding agents, conversations, projects and tasks. Both apps share device pairing.

## Documentation

[Setup](SETUP.md) · [Pairing](docs/PAIRING.md) · [Media](docs/MEDIA.md) · [Harness](docs/HARNESS.md) · [Development](AGENTS.md)

## Licensing

Original housebot code authored by Cyrus Freshman is licensed under the [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE). Third-party and adapted components retain their respective applicable license terms and attributions. See [notices](notices/) and the component-level license files, including [Kulo's AGPLv3 notice](notices/Kulo-NOTICE.md) and [source adaptations](notices/MODIFICATIONS.md). These third-party licenses are not replaced by MITNC-1.0.
