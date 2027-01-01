# Registered camera catalog

The local guest reader can attach a complete registered-camera inventory to its existing authenticated owner poll. It derives camera IDs only from paired sensor viewer grants and the local camera registry, excludes hidden/non-camera endpoints, and sends no frames or credentials in the inventory. Missing inventory input leaves the previous server inventory unchanged.

`modules/guest/owner-release/server/registered-camera-catalog.mjs` is the verified pure catalog implementation for a compatible remote broker. It replaces each owner’s camera inventory separately and preserves configured native/map capabilities. Registration is not a new guest grant.

The current portable guest server predates the live owner lease, public-link and household models. Its existing poll ignores the optional inventory field; the pure catalog is therefore intentionally not wired into that server. Complete remote dynamic camera support on a fresh public installation requires reconciliation of that compatible remote stack. Do not replace an older server with private deployment files or assume this module alone enables remote video access. Existing fixed capabilities and guest grants continue to apply.

Run `node tests/registered-camera-catalog.mjs` for generated inventory and owner-isolation checks. This test creates no real grants or media streams.
