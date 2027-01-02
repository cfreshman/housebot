# Scoped static release (existing leaf assets)

Use the current deployed static manifest and an exact snapshot of registered files. Specify explicit assets, HTTPS host/path readback routes, and each direct source reference in the catalog (schema 1). No default host or household is embedded.

`python tools/scoped-static.py --catalog catalog.json --snapshot snapshot --baseline-manifest baseline.json --change target=reviewed-body-file --out fresh-review`

The builder verifies every snapshot hash, rewrites only direct/transitive references using content hash query tokens, emits existing hub/guest manifests and an exact sealed Guest CAS operator. Review the resulting asset scope and run one relevant actual renderer test. Use the existing authenticated deployment channel; no credentials or deployment addresses belong in the catalog source. Verify served HTTPS bytes against routes.json before and after deployment. Hub uses the existing normal static installer named mode: node static-release.mjs install-housebot-scoped STAGE ROOT check|activate|restore MANIFEST_SHA. It admits exact existing Housebot public assets only, checks all outgoing global stamp hashes and leaves them unchanged. Full stamp mode remains the ordinary path for all other scope. Guest uses the sealed operator under the existing service root and ordinary operator admission:
`python3 guest-static-cas.py STAGE EXISTING_GUEST_ROOT check|activate|restore`.
The operator requires exact existing regular files, preserves ownership/mode on POSIX, stores rollback and reverses completed swaps on failure. If public route readback or existing service identity fails, use restore. Newly introduced assets or changed server/permission scopes require the existing additive/service release procedure, not this existing-file fast path.

Do not globally change unrelated release markers or service workers unless they actually reference the affected asset. Do not restart services for ordinary static-only files. Update the exact baseline after verified deployment.
### Existing scanner timing provenance

Generate the reviewed leaf from the exact historical 289 scanner with `node tools/room-capture-timing-followup.mjs CURRENT_ROOM_CAPTURE_MJS FRESH_CANDIDATE_MJS`. Use the scoped static builder with both owner app import references to the scanner and both owner HTML references to those apps. The content hash closure updates only the existing scanner, the two owner apps, and their HTML cache references; no global stamp or Guest asset changes. Keep the prior historical generator intact. The optional Generic Sensor observations use the existing motion selection and only already-granted browser permissions. Unsupported or prompt/denied browsers retain the same MediaRecorder workflow. Browser capability flags and reading timestamps are not physical shutter timing, raw hardware IMU or exact encoded-frame identity.

Optional native scan regressions (with existing NumPy/SciPy/OpenCV dependencies) are `python -B tests/scan-timing-evidence.py` and `python -B tests/scan-semantic-evidence.py`; they use generated data only.
