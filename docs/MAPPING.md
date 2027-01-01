# Current room map and weekly archive

Housebot has one accepted best current room map. Saved phone scans are immutable evidence. Every completed scan should contribute its usable registered observations through the existing room-capture-index worker, native COLMAP depth, Voxblox surface, OctoMap occupancy, and Khronos change-aware composition. Intermediate candidates and native receipts are evidence, not additional current maps.

A partial scan does not replace the historical room. Unobserved prior geometry remains; only verified changed observations can reconcile observed regions. Native candidates remain separate until the selected map is actually the better current estimate. A visual overlay is not authoritative composition.

The current map owner maintains one atomic accepted manifest at the existing installation state root: state/calibration/current-room-map/current.json. The manifest references the exact accepted composition, its immutable canonical mesh artifact, native-to-Station frame transform, capture end and comparison receipt. current_map_authority.py implements the selection operation; the caller supplies the actual map owner's selection basis. It never changes raw captures or existing candidate artifacts. Future native composition reads this accepted map as its prior measured geometry, using the exact stored transform and conservative prior observation cutoff.

weekly_map_archive.py archives the prior accepted map before replacement and at the existing mapper's idle maintenance tick. It uses a standard ZIP/Deflate compressed full snapshot, one file under state/calibration/current-room-map/weekly/ per completed local ISO calendar week in which accepted map content changed. It compares exact canonical geometry/frame asset digests, not scan IDs, logs, or receipt timestamps. An identical accepted map produces no additional snapshot. If offline across weeks, only an actual retained accepted state is archived, never invented intervening versions. Original evidence and historical snapshots have no destructive expiry.

No per-scan user-facing timeline or delta codec. Most numeric map values may change after a new scan; a simple compressed full weekly snapshot is preferred. Revisit a standard spatial block delta only if actual consecutive accepted-map measurements demonstrate substantial savings.

The current default Gaussian room is preserved until a genuinely better coherent native candidate is selected and its actual consumers are updated to the single current-map authority. No rough partial preview replaces it.
