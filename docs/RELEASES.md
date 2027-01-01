# Existing-home releases

## Source and installed roots

The editable source is the unified checkout. Use [the development path reference](DEVELOPMENT-PATHS.md) and [scoped releases](SCOPED-RELEASE.md) for an individual change. The private runtime is a separate installation. Preserve its original state, grants, audio, media, calibration and native resources. Replacing a build must never initialize a new home.

The original source digests in `modules/layout.json` are the comparison baseline. `modules/revisions.json` records reviewed follow-up source hashes. `modules/additions.json` registers files introduced after that baseline, which may be absent on a prior installed release. Only the operator receipt in `assembly.json` says which version and which override actually owns a runtime path. The baseline, the editable checkout and the running installation can be different.

## Reproduce the application clients

The browser build has its own reviewed inputs. `modules/browser.json` indexes 177 browser sources, sharing existing modules by content. Normalized templates exclude installation-specific values. `packages/ui` owns the design and reusable layout. `tools/deployed-ui.mjs` integrates that package with the original paired clients, measured-room renderer, camera actions, intercom, guest permissions, calls, tasks and chat.

For an isolated inspection, run the commands below from the checkout. Use fresh directories and a development-only version. Never activate this example on a deployed service.

```sh
python -B tools/browser-source.py ../browser-base
node tools/deployed-ui.mjs ../browser-base ../browser-review 2027.01.01.246
```

For an existing authorized installation, `--existing <private-baseline-site>` on the first command reads only the reviewed original source spans in place. Do not export that output. A build of the installed release reproduced all 200 prepared site files byte-for-byte. The source snapshot intentionally omits owner credentials, deployment configuration, avatars, external media and signed receiver artifacts. They stay on the approved host. This client build is an overlay for the existing hub. It does not provision a complete standalone relay.

The existing site installer is in `modules/desktop/messages/static-release.mjs`. Use the installed hub baseline and the release management policy in [the handoff](CUTOVER.md). Rehearse check, activate and restore against a disposable copy of the actual changed files. Record their preimage hashes. Verify the running app selector, main shell, compiled worker and release marker agree. Preserve unrelated assets. Apply with the original installer, release marker last. Compare every changed response to its expected bytes over the installation's HTTPS origin. Never replace a signed receiver during a UI update.

## Lifecycle and verification

The existing Windows configuration adapter reads the operator profile and preserves its loaded project configuration. The project API runtime keeps its existing single-file checks. The optional Pi SDK and durable runner packages stay in their installed dependency locations. Check actual availability through the existing controller. A count of agent rows alone is insufficient. Never test provider availability by starting another scheduled job.

When comparing browser output, separate static deployment evidence from authenticated behavior. A clean browser should stop at pairing. Never copy another browser's identity. The release was checked at 393 × 793 CSS pixels at 3× and 1440 × 960, with both motion settings. A synthetic nonzero inset test checked card padding independently from safe-area allocation. The reviewer should use a paired device to verify media and actual phone behavior.

The paired review used the actual client, a generated local account and the isolated encrypted publisher. The room and camera images came from authorized installed sources. The test used sampled frames. It did not place a real call, send a chat message, change a production grant or trigger an agent job. Output that contains home imagery stays outside this package.
