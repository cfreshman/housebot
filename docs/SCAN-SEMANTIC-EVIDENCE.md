# Candidate semantic evidence from a saved scan

The ordinary scan watcher prepares a candidate-only plan from the qualified calibrated-depth receipt. When geometry candidate products are ready, it may launch one semantic view through the existing owner-private configured instance/semantic provider per ordinary watcher cycle. It does not create another scheduler, change the accepted room map, or identify a persistent object. Existing jobs and the cooperative scan resource lease remain authoritative. A provider or resource failure leaves prior verified view receipts available for a later cycle.

## Existing provider contract

This uses `instance-segment-provider.json` just as the existing question-loop `segment_inference_libre` client does: an owner-private pinned endpoint and its existing local credential, the supported `LibreYOLO26n-seg` model and `ConceptGraphs-CLIP-B32` semantic model. No new account, external service, or credential is required. The endpoint's existing authenticated `GET /health` must include a fresh numeric resource sample:

```json
{
  "ready": true,
  "workerResources": {
    "sampledUnixMs": 1700000000000,
    "ram": {"availableMiB": 8192},
    "basis": "provider's current native memory observation"
  }
}
```

The numbers above illustrate the schema only, not actual machine capacity or a prescribed threshold. Existing authenticated/private provider configuration determines which machines may receive a scan raster; do not add another recipient. The sample must be collected on the serving host at the time of the request, not inferred from accelerator allocator memory or old data. A native implementation can use its supported OS memory API; on macOS, `vm_stat` free plus inactive pages gives a conservative reclaimable-memory estimate, with actual kernel page size converted to MiB. Keep this additive to the existing authenticated health route and return unavailable if host measurement fails. Do not create a public health listener.

## Measured resource admission

The normal watcher looks for `state/room-captures/native-semantic-resource-profile.json`. A configured installation must measure its own provider on a bounded representative segmentation plus semantic-feature job, then retain the immutable measurement receipt. The profile records the exact mask and feature model hashes, the provider binding digest (canonical JSON of the existing host, port, certificate pin, capability, and model identifiers), measured `ramMiB` and `gpuMiB`, the local `profileReceiptPath`, and its SHA-256 `profileReceiptSha256`. Do not copy another household's profile or infer capacity from device branding. No profile or unknown current provider capacity means no background inference. Existing current world/audio freshness and scan resource admission are reused.

## Evidence and identity

Each candidate view is keyed by the native receipt, image SHA, exact encoded raster, depth artifact, model/checkpoint and upstream source hashes. Completed per-view indexes are durable and permit one-at-a-time continuation. The native undistorted RGB-D mask pixels are projected using the supplied `K, R, t` and actual valid depths. The derived point evidence retains the declared frame and units; nonmetric COLMAP reconstruction units are never relabeled as meters. No new object graph node or match is accepted solely from semantic similarity or a single surface observation. Full ConceptGraphs native spatial association still requires its qualified metric transform, native dependency and upstream quality criteria; the existing candidate evidence is not an identity claim. The tests use generated fixtures; they do not exercise a physical home, claim real inference, or contact a configured provider.
