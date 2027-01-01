"""Atomic single accepted-room-map manifest, consumed by the existing mapper.

Validated native composition is accepted by the existing map owner automatically. This module is not another daemon or history
store. Native candidate outputs and original captures remain immutable, and the
only user-facing map version pointer is current.json. Weekly full archives are
made from the prior accepted map at its completed calendar week.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import tempfile

from weekly_map_archive import archive_current, canonical, sha


def read(p):
    return json.loads(Path(p).read_bytes())


def asset(source, name, expected=None):
    p = Path(source).resolve()
    result = {"name": name, "path": str(p), "bytes": p.stat().st_size, "sha256": sha(p)}
    if expected is not None and any(result[k] != expected[k] for k in ("bytes", "sha256")):
        raise ValueError(f"Selected map artifact changed: {name}")
    return result


def ref(p):
    p = Path(p).resolve()
    return {"path": str(p), "sha256": sha(p)}


def content_digest(frame, assets):
    identity = {"mapFrameSha256": frame,
        "assets": sorted(({k: a[k] for k in ("name", "bytes", "sha256")} for a in assets),
                         key=lambda a: a["name"])}
    return hashlib.sha256(canonical(identity)).hexdigest()


def accept_composed_map(*, current, archive_dir, composition_receipt, job,
                        frame_transform, evaluation_receipt=None,
                        selection_basis="Automatic native composition of validated current and historical evidence"):
    """Accept one verified native composition; comparison is optional diagnostic evidence."""
    current = Path(current)
    arc = Path(archive_dir)
    comp = Path(composition_receipt).resolve()
    job = Path(job).resolve()
    align = Path(frame_transform).resolve()
    evaluate = Path(evaluation_receipt).resolve() if evaluation_receipt is not None else None
    source = read(comp)
    spec = read(job)
    proof = read(evaluate) if evaluate else None
    if source.get("kind") != "native-khronos-current-historical-composition-candidate" or source.get("isAuthoritative") is not False or source.get("mapModified") is not False:
        raise ValueError("Expected the existing native composed candidate")
    frame = source["identity"]["candidateFrameSha256"]
    identity = spec["identity"]
    if frame != identity["candidateFrameSha256"]:
        raise ValueError("Composed candidate uses a different registered map frame")
    source_transform = ref(align)
    if source_transform["sha256"] != source["input"]["jointToStationSha256"]:
        raise ValueError("Composed surface uses a different native-to-Station transform")
    m = next(x for x in source["artifacts"] if x["name"] == "composed-native-candidate.ply")
    mesh = asset(comp.parent / m["name"], "composed-native-candidate.ply", expected=m)
    if proof is not None and (proof.get("candidateReceiptSha256") != sha(comp) or proof.get("candidateMeshSha256") != mesh["sha256"] or proof.get("candidateFrameSha256") != frame or proof.get("jobSha256") != sha(job) or proof.get("mapModified") is not False):
        raise ValueError("Independent comparison does not evaluate this actual composition")
    if not isinstance(selection_basis, str) or not selection_basis.strip():
        raise ValueError("Selection must state the map owner's actual choice")
    if not identity.get("captureSession") or not isinstance(identity.get("captureFinishedUnixMs"), int):
        raise ValueError("Actual selected map has no capture identity/end time")
    assets = [mesh, asset(align, "frame/joint-to-station.json")]
    digest = content_digest(frame, assets)
    # Existing accepted state is read before any replacement and archived only
    # if its changed week ended. No candidate or repeated receipt creates history.
    previous = read(current) if current.is_file() else None
    if previous:
        if previous.get("isAuthoritative") is not True:
            raise ValueError("Existing current pointer is not accepted map authority")
        archive = archive_current(current, arc)
        if previous.get("mapContentSha256") == digest:
            return {"phase": "current-map-content-unchanged", "mapContentSha256": digest, "archive": archive}
        if identity["captureFinishedUnixMs"] < previous["captureFinishedUnixMs"]:
            return {"phase": "older-scan-retained-as-evidence", "mapContentSha256": previous["mapContentSha256"], "archive": archive}
        prevref = sha(current)
    else:
        archive = {"phase": "no-previous-accepted-map"}
        prevref = None
    now = dt.datetime.now(dt.timezone.utc)
    manifest = {
        "schema": 1, "kind": "accepted-current-room-map", "isAuthoritative": True,
        "mapContentSha256": digest, "mapFrameSha256": frame,
        "acceptedAtUnixMs": int(now.timestamp() * 1000),
        "captureSession": identity["captureSession"],
        "captureFinishedUnixMs": identity["captureFinishedUnixMs"],
        "canonicalAssets": assets, "sourceCompositionReceipt": ref(comp),
        "frameTransform": source_transform, "comparisonReceipt": ref(evaluate) if evaluate else None,
        "sourceScanJob": ref(job), "selectionBasis": selection_basis.strip(),
        "scope": "Single current best estimate in exact registered map frame. Prior unobserved surfaces preserved by native composition; unknown is not free.",
    }
    current.parent.mkdir(parents=True, exist_ok=True)
    fd, tmpname = tempfile.mkstemp(prefix=".current-map-", suffix=".json", dir=current.parent)
    staged = Path(tmpname)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(canonical(manifest) + b"\n")
            f.flush()
            os.fsync(f.fileno())
        # The sole existing map owner serializes calls. Detect unexpected
        # concurrent authority writes rather than replacing a newer estimate.
        if (sha(current) if current.is_file() else None) != prevref:
            raise ValueError("Accepted current map changed during selection")
        os.replace(staged, current)
        return {"phase": "accepted-current-map", "mapContentSha256": digest,
                "current": str(current.resolve()), "currentManifestSha256": sha(current),
                "archive": archive, "mapModified": True}
    finally:
        if staged.exists():
            staged.unlink()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--current", type=Path, required=True)
    p.add_argument("--archive-dir", type=Path, required=True)
    p.add_argument("--composition-receipt", type=Path, required=True)
    p.add_argument("--job", type=Path, required=True, help="Exact current dense job.json")
    p.add_argument("--frame-transform", type=Path, required=True)
    p.add_argument("--evaluation-receipt", type=Path)
    p.add_argument("--selection-basis", default="Automatic native composition of validated current and historical evidence")
    a = p.parse_args()
    print(json.dumps(accept_composed_map(
        current=a.current, archive_dir=a.archive_dir,
        composition_receipt=a.composition_receipt, job=a.job,
        frame_transform=a.frame_transform, evaluation_receipt=a.evaluation_receipt,
        selection_basis=a.selection_basis)))


if __name__ == "__main__":
    main()
