# housebot harness

This optional app uses the same paired owner and device registry as housebot. It works without a model runtime. A registered agent's presence in the roster is informational. It never authorizes execution, spending, network access or a new receiver.

## Using the local workspace

1. Enable the harness in the existing private home configuration as described in [setup](../SETUP.md). Open **More → housebot harness** from housebot or visit `/harness/` in the paired browser profile.
2. Start in **More → Projects**. Create a local project, add selected UTF-8 files or paste a relative file path and contents, and verify what was saved. Search the source by literal text. A result opens at its line. Use **Load more** to continue a long file. Add a note with a type such as decision or verification. Seal a baseline only when the file set is complete. Sealing preserves that snapshot and prevents additions.
3. Add a task from the project to create a linked plan. From **Tasks**, set an assignee, status, priority, due date, parent, dependencies and a goal. A local assignment records responsibility. It does not wake the named agent. Use the task editor to claim, release, add timeline notes or archive. Resolve simultaneous edits by reopening the latest record.
4. **Agents** shows the connected roster and locally assigned tasks. Choose a person or model to open its conversation or prepare a new task. If no controller is installed, use the local workspace links. The built-in preview uses generated identities.
   Use **New track** to record an objective for the selected agent. Link tasks and plans, then add dated progress notes. Under **More → Tracks**, filter by state, open linked work, change the objective, pause a track, or mark it complete. This organizes work without waking an agent.
5. In **Chat**, select personal notes or a conversation. Save a draft or a note. Search messages, page back, reply to an item, create a task from it, or pin it to the main table. A plain installation saves notes locally. A connected delivery adapter must supply a matching receipt before the app can show delivery. The tests use a generated in-process recipient. They do not submit anything to an external model.
6. **More → Table** opens spatial notes. Create a table, add a note, edit its position, drag, pan, zoom, fit, search or archive. The list below the canvas gives direct access to each matching note, including long content or notes outside the current viewport.
7. **More → Automations** saves local schedule definitions. Choose a one-shot time, weekly days and zone, interval or event topic. Set context, queue policy and enabled state. The original scheduler materializes due work when the schedule list is opened. Inspect the history, pause or cancel. There is no always-on dispatcher, event publisher or connected execution worker in this release. Queued work has not run.
8. **More → Settings** saves the local display name, launch view, default conversation, task sorting, completed-task visibility, task details and Enter-key behavior. These settings apply to the home workspace. Pairing and device edits still use the shared home service.

## Implementation and storage

The private home directory contains the independent workspace files below. Back up the complete directory while the candidate is stopped. Do not commit the state or regenerate the key. Preview uses temporary in-memory stores.

| File | Contents |
|---|---|
| `harness.key` | Per-home workspace key material for the original board encryption helpers |
| `harness-board.sqlite` | Board, claims, goals, timeline notes and table records using the existing schemas and encrypted payload formats |
| `harness-local.sqlite` | Local project snapshots, source text, notes, command receipts, preferences, drafts and conversations |
| `harness-schedules.sqlite` | Existing scheduler definitions, encrypted instructions and queue history |

The service account can read local project text, drafts, messages and workspace key material. Use the operating system's private directory permissions and volume protection. This design does not provide end-to-end secrecy against the server operator. Local workspace contents are shared with paired owner sessions. Sensor credentials cannot access these operations.

**Existing installations.** Local records are separate from the existing production board, mailboxes, worktrees, live scheduler and permission grants. No import or automatic merge occurs. Existing roles in the live system are unchanged. Verify credentials, provenance and revisions on an approved private migration copy before attempting historical transfer. The local board endpoint operates only on its new SQLite database, inside the authenticated home server. The browser cannot choose a privileged transport role. The optional roster provider reads the existing controller. The local board cannot trigger that controller.

## Functional audit

The table compares the standalone workspace with the prior client. The [full installation assembly](CUTOVER.md) retains the original client, chat and push workers, desktop runner, board operations and control modules for the remaining workflows. Source coverage and compilation alone do not establish live execution. Keep the existing authority for these actions through cutover.

| Original surface and source | Implemented and tested in the new tree | Exact gap before parity |
|---|---|---|
| Companion pairing, connect and board invitations | Shared approval, account scopes, device list and durable identity. Harness off → on → off → on preserved the original generated registry bytes. | Legacy cross-origin session transfer, signed receiver installation and existing production board adoption need a separate migration. |
| Agents panel and computer settings | Roster adapter, availability, host, model, assignments, profile selection, local task creation and conversation navigation. | Profile portraits, aliases, ratings, public activity history, agent stop and receiver control are pending. |
| Board, task notes and claims | Reuses board data, claim epoch, dependency and cycle checks, versions, goal receipts, item encryption, SQLite D1 adapter and paged notes. Earlier edits cannot overwrite a newer task or claim. | Live linked jobs, remote board synchronization, approval requests and execution routing remain on the incumbent system. |
| Agent tracks | Original encrypted track records and timelines, active, paused and completed states, work links, optimistic revisions and older-note paging. | Import of historical tracks from an existing remote board remains pending. |
| Projects and source store | Original text validation, checksums, file manifests, search, paging, typed notes, immutable baseline, revision checks and stable project request receipts. No code runs when imported. | Candidate branches, patch trials, sandbox execution, diff review, Git operations and model-driven edits are pending. |
| Conversation | Local drafts and history, replies, literal search, older pages, task and table references. Generated delivery and duplicate receipt tests. | No production mailbox connection, incoming agent streaming, attachments, audio, speech, push, voice profiles, automatic replies, message ratings or model invocation. |
| Table | Existing table wire, metadata, coordinates and conflict-aware saves. Notes, selection, search, move and archive. | Full document, media and asset attachments, linked artifacts and multi-user synchronization remain pending. |
| Automations | Original SQLite automation store, time zones, recurring/one-shot/interval definitions, event definitions, due queue, versions, history, pause and cancel. | No background dispatcher, live event ingress or receiver wake. No remote job was run. |
| Settings and system panels | Implemented preferences above, shared pairing, device management and the read-only coordinator, queue and receiver health panel. | Media source control, push and previews, wake-word settings, station mirror, usage plots, computer permissions, account disconnection and other host-level changes have no live controls here. |

The standalone path imports only the source modules needed for these workflows. Third-party license and provenance texts are retained under `notices/`. License compatibility and distribution review are pending before publication.
