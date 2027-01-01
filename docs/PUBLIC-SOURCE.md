# Public source and operator-only inputs

The repository includes source and neutral templates, not an installation. Use the reviewed release manifest and `python -B tools/migrate.py stage <fresh-directory>` to make an independent source export. Do not include generated assemblies, local deployment values, private home state, credentials, recordings, retained observations, or operator release receipts. A fresh home uses the setup guide; a deployed home retains its private configuration and identity.

Three historical optional operator deployment helpers no longer have an embedded deployment address. They are not required by ordinary setup or the portable enrollment test. Their original release-specific checks remain, and any values belong only in the operator's private environment:

- `modules/displays/KioskArchive/LoadingSite/publish.mjs.in`: `HOUSEBOT_LOADING_SSH_TARGET` is the existing authorized SSH account and host, supplied as `account@host`. No host is assumed. Testable pure publication helpers can still be imported without connecting.
- `modules/media/archive-isolation/queue-overlay.ps1.in`: `HOUSEBOT_ARCHIVE_EXPECTED_ADDRESS` is the explicitly verified deployment address, and `HOUSEBOT_ARCHIVE_EXPECTED_STAGE` is the exact operator-approved stage for this historical package. The existing DNS, host-key, stage, package hash, call-state and release checks remain; the normal setup never invokes this helper.
- `modules/sensors/sensor-names-core/remote.py`: `HOUSEBOT_SENSOR_NAMES_SSH_TARGET` identifies the existing authorized account and host. The original release manifest, preimages and private operator receipts are not included with the source. Never run this historical release helper as fresh-home setup.

The native compose, registration and Hydra transport test generates neutral packets and disposable loopback credentials. It verifies serialization and transfer, not actual native geometry or registration accuracy. The watcher queue fixtures use neutral generated data and require the documented media Python dependencies. The optional `tests/exact-bookmark-recovery.py --help` replay requires explicit operator-owned module and retained-evidence paths; no private traces, databases or machine configuration are shipped, and it is not a normal clean-install prerequisite.

Original project and third-party component licensing are described in [the README](../README.md). Retain the component-level notices.
