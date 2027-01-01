"""Read enrolled camera packets and their actual independent calibration receipts.

No acquisition, registration, pose inference, control or pose permissions. A
stream epoch belongs to a packet. A verified optical epoch belongs to the lens.
"""
import hashlib
import io
import json
from pathlib import Path
import time
from datetime import datetime
from browser_sensor_registry import ids


def timestamp(t):
    d = datetime.fromisoformat(t.replace('Z', '+00:00'))
    if d.tzinfo is None:
        raise ValueError("missing receiver clock offset")
    return d.timestamp()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def enrolled(state, source):
    return source in ids(state, 'camera')


def fixed(state, source, reg):
    return ((reg.get('opticalModel') or {}).get('kind') == 'pinhole-radial-v1'
            and enrolled(state, source))


def packet(v):
    c = v.get('captureClock') or {}
    return bool(v.get('packetIdentity') and c.get('streamEpoch')
                and type(c.get('sequence')) is int and type(c.get('receivedUtcNs')) is int)


def authority(state, source, reg_bytes, map_sha, *, now=None):
    """Match the exact independent registration and its acknowledged frame."""
    now = time.time() if now is None else now
    root = Path(state)
    reg = json.loads(reg_bytes.decode('utf-8-sig'))
    if not fixed(root, source, reg):
        return None
    try:
        a = json.loads((root/'camera-calibration-status.json').read_bytes())
        r = a['sources'][source]
        lens = reg['lensCalibration']
        model = reg['opticalModel']
        if not (
            a['schema'] == 1 and a['authority'] == 'independent-camera-registration'
            and r['source'] == source and r['state'] == 'registered'
            and r['validCameraGeometry'] is True and r['alignment']['status'] == 'stable'
            and r['registrationSha256'] == digest(reg_bytes)
            and r['registrationGeneration'] == reg['registeredAt']
            and lens['validated'] is True and model['validated'] is True
            and lens['epoch'] and lens['epoch'] == r['lensEpoch']
            and lens['activationEvidence']['source'] == source
            and map_sha and reg['mapFrameSha256'] == map_sha
            and r['frameWidth']*model['height'] == r['frameHeight']*model['width']
            and r['frameSha256'] and all(-.5 <= now-timestamp(t) <= 3.5
                                          for t in (a['updatedAt'], r['observedAt']))
        ):
            return None
        return r
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return None


def matches(frame, r):
    return bool(r and packet(frame)
                and frame.get('source') == r['source']
                and frame.get('sha256') == r['frameSha256']
                and frame.get('observedAt') == r['observedAt']
                and frame.get('width') == r['frameWidth']
                and frame.get('height') == r['frameHeight'])


def read(state, source):
    """Prefer the fresh, exact authority sample for geometry. An ordinary
    available frame has its own useful 2D evidence even without registration."""
    from external_camera_ring import latest, frames
    from PIL import Image
    state = Path(state)
    if not enrolled(state, source):
        raise ValueError("unknown camera source")
    reg_path = state/'calibration'/(source+'-registration.json')
    map_path = state/'calibration/reference-display-transform.json'
    chosen = proof = None
    try:
        reg_bytes = reg_path.read_bytes()
        map_hash = digest(map_path.read_bytes())
        r = authority(state, source, reg_bytes, map_hash)
        if r:
            at = timestamp(r['observedAt'])
            rows = [row for row in frames(source, at-.00001, at+.00001)
                    if matches(row[1], r) and digest(row[2]) == r['frameSha256']]
            if (len(rows)==1 and -.25 <= time.time()-at <= 2
                    and reg_path.read_bytes()==reg_bytes and digest(map_path.read_bytes())==map_hash):
                chosen, proof = rows[0], r
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    if chosen is None:
        chosen = latest(source, age=2.)
    if not chosen:
        raise RuntimeError("fresh exact frame unavailable")
    _, m, raw = chosen
    if not (m['source']==source and m['mediaType']=='video-frame' and packet(m)
            and -.25<=time.time()-timestamp(m['observedAt'])<=2 and digest(raw)==m['sha256']
            and enrolled(state,source)):
        raise RuntimeError("fresh exact frame unavailable")
    with Image.open(io.BytesIO(raw)) as image:
        if image.format!='JPEG' or image.size!=(m['width'],m['height']):
            raise ValueError("packet dimensions or encoding changed")
    lens = dict(status='observation-only',cameraGeometryValid=False,
                validForPoseGeometry=False,cameraRegistrationGeneration=None,epoch=None)
    if proof:
        lens.update(status='registered-fixed-optics', phase='settled', epoch=proof['lensEpoch'],
                    cameraGeometryValid=True,cameraGeometryAuthority='independent-camera-registration',
                    cameraAuthorityObservedAt=proof['observedAt'],cameraAuthorityFrameSha256=proof['frameSha256'],
                    cameraRegistrationGeneration=proof['registrationGeneration'],
                    registrationSha256=proof['registrationSha256'],mapTransformSha256=map_hash)
    v = {k:m[k] for k in ('source','mediaType','observedAt','sha256','width','height','sourceFrameWidth',
          'sourceFrameHeight','captureClock','packetIdentity','input','timeBasis','qualityTier','originalFrameSha256',
          'archiveDerivation') if k in m}
    v.update(clock=m['captureClock'], frameVersion=m['observedAt']+':'+m['sha256'],
             imageCoordinateUnits='normalized-parent-image [0,1], top-left origin',
             lensEpoch=lens['epoch'],lensContext=lens,registrationGeneration=lens['cameraRegistrationGeneration'],
             worldGeometryEligible=bool(proof),validForPoseGeometry=False,temporalRegistrationVerified=False)
    return v, raw


def current_binding(state, source, reg_bytes, frame, expected_map):
    """Recheck numeric authority around the separate exact-frame feature test.

    It may have advanced to another frame from the same registration. Never
    apply a later registration or transfer the later frame's optical match.
    """
    lens = frame.get('lensContext') or {}
    original_map = lens.get('mapTransformSha256')
    if not original_map or (expected_map is not None and expected_map != original_map):
        return False
    if digest((Path(state)/'calibration/reference-display-transform.json').read_bytes())!=original_map:
        return False
    status = authority(state,source,reg_bytes,original_map)
    return bool(status and packet(frame) and frame.get('source')==source
                and lens.get('cameraGeometryValid') is True and lens.get('status')=='registered-fixed-optics'
                and lens.get('registrationSha256')==status['registrationSha256']
                and lens.get('cameraRegistrationGeneration')==status['registrationGeneration']
                and lens.get('epoch')==status['lensEpoch']==frame.get('lensEpoch')
                and lens.get('cameraAuthorityFrameSha256')==frame.get('sha256')
                and lens.get('cameraAuthorityObservedAt')==frame.get('observedAt'))
