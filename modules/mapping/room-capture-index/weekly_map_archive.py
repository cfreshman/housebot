"""One current map, with a compressed snapshot only for a completed changed week.

The existing map owner calls archive_current at its normal maintenance tick and
before replacing the accepted current manifest. Intermediate scan candidates are
not accepted current maps. Original captures and candidate artifacts are never
moved, deleted or edited by this module. Standard ZIP/Deflate, no delta codec.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import tempfile
import zipfile


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def week(date):
    y, w, _ = date.isocalendar()
    return f"{y:04d}-W{w:02d}"


def logical_name(value):
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        raise ValueError("Invalid portable map asset name")
    p = PurePosixPath(value)
    if p.is_absolute() or str(p) != value or any(x in (".", "..") for x in p.parts):
        raise ValueError("Map asset name is not a portable relative path")
    return value


def inspect_current(current_manifest):
    """Return accepted content identity and verified immutable asset sources.

    The current-map authority supplies the actual current manifest, with
    isAuthoritative=true, acceptedAtUnixMs, mapFrameSha256, and canonicalAssets
    [{name,path,sha256,bytes}]. Candidate receipts are not this manifest.
    Paths are relative to the current manifest unless already absolute.
    """
    path = Path(current_manifest).resolve()
    with path.open("rb") as f:
        raw = f.read()
    current = json.loads(raw)
    if current.get("isAuthoritative") is not True:
        return None
    accepted = current.get("acceptedAtUnixMs")
    if not isinstance(accepted, int) or isinstance(accepted, bool) or accepted <= 0:
        raise ValueError("Accepted current map has no actual acceptance timestamp")
    frame = current.get("mapFrameSha256")
    if not isinstance(frame, str) or len(frame) != 64:
        raise ValueError("Accepted current map has no exact frame identity")
    sources = {}
    items = []
    for a in current.get("canonicalAssets", []):
        name = logical_name(a["name"])
        if name in sources:
            raise ValueError("Duplicate accepted map asset name")
        p = Path(a["path"])
        if not p.is_absolute():
            p = path.parent / p
        p = p.resolve()
        if not p.is_file() or p.stat().st_size != a["bytes"] or sha(p) != a["sha256"]:
            raise ValueError(f"Accepted current map asset changed: {name}")
        sources[name] = p
        items.append({"name": name, "bytes": a["bytes"], "sha256": a["sha256"]})
    if not items:
        raise ValueError("Accepted current map has no canonical assets")
    items.sort(key=lambda a: a["name"])
    identity = {"mapFrameSha256": frame, "assets": items}
    content = hashlib.sha256(canonical(identity)).hexdigest()
    return {
        "acceptedAtUnixMs": accepted,
        "acceptedMapId": current.get("mapContentSha256", current.get("mapId", content)),
        "canonicalContentSha256": content,
        "sourceCurrentManifestSha256": hashlib.sha256(raw).hexdigest(),
        **identity,
    }, sources


def archive_manifest(path):
    with zipfile.ZipFile(path, "r") as z:
        return json.loads(z.read("map-manifest.json"))


def verify_archive(path, expected):
    """Read each standard ZIP member and verify original content, not metadata."""
    with zipfile.ZipFile(path, "r") as z:
        actual = json.loads(z.read("map-manifest.json"))
        if actual != expected:
            raise ValueError("Archive manifest differs from accepted snapshot")
        names = ["map-manifest.json"] + ["assets/" + a["name"] for a in actual["assets"]]
        if sorted(z.namelist()) != sorted(names):
            raise ValueError("Archive contains unexpected or missing members")
        for a in actual["assets"]:
            zi = z.getinfo("assets/" + a["name"])
            with z.open(zi, "r") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            if zi.file_size != a["bytes"] or digest != a["sha256"]:
                raise ValueError(f"Archive member differs: {a['name']}")
    return True


def archive_current(current_manifest, archive_dir, *, now=None):
    """Archive the accepted current map for its completed local-calendar week.

    Call before a new map is accepted, and on the existing worker maintenance
    tick. If stopped across several weeks, only the actual changed retained
    state is archived, labelled by its last accepted week; no fabricated
    intervening copies. An identical content hash does not produce an archive,
    even if acceptance timestamps, receipts, or scan IDs changed.
    """
    current_manifest = Path(current_manifest)
    archive_dir = Path(archive_dir)
    if not current_manifest.is_file():
        return {"phase": "awaiting-accepted-current-map"}
    # Cheap authority/week checks before hashing any large geometry.
    current_raw = current_manifest.read_bytes()
    current = json.loads(current_raw)
    if current.get("isAuthoritative") is not True:
        return {"phase": "not-an-accepted-current-map"}
    accepted = current.get("acceptedAtUnixMs")
    if not isinstance(accepted, int) or isinstance(accepted, bool) or accepted <= 0:
        raise ValueError("Accepted current map has no actual acceptance timestamp")
    if now is None:
        now = dt.datetime.now().astimezone()
        accepted_local = dt.datetime.fromtimestamp(accepted / 1000).astimezone()
    else:
        if now.tzinfo is None:
            raise ValueError("Supply an aware local clock")
        accepted_local = dt.datetime.fromtimestamp(accepted / 1000, tz=now.tzinfo)
    aw = week(accepted_local.date())
    nw = week(now.date())
    if aw >= nw:
        return {"phase": "current-week-not-complete", "week": aw}
    prior = sorted(archive_dir.glob("weekly-????-W??.zip")) if archive_dir.is_dir() else []
    last = archive_manifest(prior[-1]) if prior else None
    # The existing watcher may check repeatedly. An unchanged accepted
    # manifest already archived requires no recurring large asset readback.
    if last and last.get("sourceCurrentManifestSha256") == hashlib.sha256(current_raw).hexdigest():
        return {"phase": "unchanged-since-last-archive", "week": aw,
                "contentSha256": last["canonicalContentSha256"]}
    inspected = inspect_current(current_manifest)
    if inspected is None:
        return {"phase": "not-an-accepted-current-map"}
    doc, sources = inspected
    # The accepted manifest is atomic and belongs to the single-map owner.
    # Detect a concurrent change rather than archive mixed states.
    if doc["acceptedAtUnixMs"] != accepted:
        return {"phase": "accepted-map-changed-during-archive-check"}
    if last and last["canonicalContentSha256"] == doc["canonicalContentSha256"]:
        return {"phase": "unchanged-since-last-archive", "week": aw, "contentSha256": doc["canonicalContentSha256"]}
    output = archive_dir / f"weekly-{aw}.zip"
    if output.exists():
        old = archive_manifest(output)
        if old["canonicalContentSha256"] == doc["canonicalContentSha256"]:
            return {"phase": "already-archived", "week": aw, "archive": str(output)}
        # Never overwrite a historical weekly snapshot with different contents.
        raise ValueError(f"Completed week already contains a different accepted snapshot: {aw}")
    archive_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"schema": 1, "kind": "weekly-accepted-map-full-snapshot",
                "archiveWeek": aw, "compression": "zip-deflate", **doc}
    fd, tmpname = tempfile.mkstemp(prefix=".weekly-", suffix=".zip", dir=archive_dir)
    os.close(fd)
    staged = Path(tmpname)
    try:
        with zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3, allowZip64=True) as z:
            z.writestr("map-manifest.json", canonical(manifest))
            for a in doc["assets"]:
                z.write(sources[a["name"]], "assets/" + a["name"])
        verify_archive(staged, manifest)
        # The current authority must not have changed while streaming its assets.
        if sha(current_manifest) != doc["sourceCurrentManifestSha256"]:
            return {"phase": "accepted-map-changed-during-archive-write"}
        if output.exists():
            raise ValueError("Weekly archive appeared concurrently")
        os.replace(staged, output)
        return {"phase": "archived-changed-week", "week": aw, "archive": str(output),
                "contentSha256": doc["canonicalContentSha256"], "archiveSha256": sha(output),
                "archiveBytes": output.stat().st_size, "sourceBytes": sum(a["bytes"] for a in doc["assets"])}
    finally:
        if staged.exists():
            staged.unlink()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--current", type=Path, required=True)
    p.add_argument("--archive-dir", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(archive_current(a.current, a.archive_dir)))


if __name__ == "__main__":
    main()
