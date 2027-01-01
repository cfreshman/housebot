"""Exact numeric optical history for witnessed decisions. No media or live authority."""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _binding(state, source, map_sha, proof):
    """Bind content to both the camera and the map that interpreted it."""
    digest = proof.get("registrationSha256")
    if not (
        isinstance(source, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", source)
        and proof.get("source") == source
        and proof.get("verifiedSameView") is True
        and (proof.get("sameViewEvidence") or {}).get("status") == "stable"
        and proof.get("registrationGeneration") and proof.get("lensEpoch")
        and all(isinstance(d, str) and re.fullmatch(r"[a-f0-9]{64}", d)
                for d in (map_sha, digest))
    ):
        raise ValueError("incomplete verified optical binding")
    base = Path(state) / "calibration"
    if _sha((base / "reference-display-transform.json").read_bytes()) != map_sha:
        raise ValueError("map changed")
    return base / "registration-history" / ("source-" + source) / map_sha / (digest + ".json")


def _checked(data, proof, lens_context=None):
    if _sha(data) != proof["registrationSha256"]:
        raise ValueError("registration history digest mismatch")
    registration = json.loads(data.decode("utf-8-sig"))
    lens = registration.get("lensCalibration") or {}
    activation = lens.get("activationEvidence") or {}
    context = lens_context or {}
    if not (
        registration.get("registeredAt") == proof["registrationGeneration"]
        and lens.get("validated") is True
        and lens.get("epoch") == proof["lensEpoch"]
        and activation.get("source", proof["source"]) == proof["source"]
        and (context.get("readbackMode") is None
             or context["readbackMode"] == lens.get("reportedMode"))
        and (context.get("requestedMode") is None
             or context["requestedMode"] == lens.get("requestedMode"))
    ):
        raise ValueError("exact decision registration no longer available")
    return registration


def preserve_registration(state, source, map_sha, proof, data):
    """Save the exact JSON bytes used to verify this view, once per binding."""
    dest = _binding(state, source, map_sha, proof)
    _checked(data, proof)
    if dest.is_file():
        if dest.read_bytes() != data:
            raise ValueError("registration history digest mismatch")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        # Concurrent publishers of this key have verified the same bytes.
        os.replace(tmp, dest)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def registration_for_witness(state, source, witness, lens_context):
    """Only for an integrity-checked historical decision with an exact frame witness."""
    proof = witness["alignment"]
    archive = _binding(state, source, witness["mapTransformSha256"], proof)
    current = Path(state) / "calibration" / (source + "-registration.json")
    try:
        data = current.read_bytes()
    except FileNotFoundError:
        data = None
    if data is None or _sha(data) != proof["registrationSha256"]:
        try:
            data = archive.read_bytes()
        except FileNotFoundError:
            raise ValueError("exact decision registration no longer available") from None
    return _checked(data, proof, lens_context)
