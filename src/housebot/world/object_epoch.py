"""Project sensor-derived object memory at the home's learning boundary.

The live tracker and archived inputs stay intact. Presentation must use
measurement provenance, not the time a process republished an old checkpoint.
"""
from collections import Counter
from datetime import datetime
from pathlib import Path
import json


def stamp(value):
    if not isinstance(value,str):
        return None
    try:
        when=datetime.fromisoformat(value.replace('Z','+00:00'))
        return when.timestamp() if when.tzinfo else None
    except (ValueError,OverflowError):
        return None


def load(root):
    path=Path(root)/'housebot-learning-boundary.json'
    if not path.exists():
        return None
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    if data.get('schema')!=1 or stamp(data.get('resetAt')) is None:
        raise ValueError('invalid object learning boundary')
    return data


def since(boundary,value):
    if not boundary:
        return True
    when=stamp(value)
    return when is not None and when>=stamp(boundary['resetAt'])


def project(state,boundary):
    if not boundary:
        return state
    prior=set(boundary.get('previousMapNodeIds') or [])
    registry=state.get('objectRegistry') or {}
    objects=state.get('objects') or {}
    def active(row):
        return row.get('id') not in prior and row.get('mapObjectId') not in prior
    def eligible(row):
        return since(boundary,row.get('lastEvidenceAt'))
    camera=[row for row in objects.get('cameraObservations') or [] if since(boundary,row.get('frameTimestamp'))]
    mapped=[row for row in objects.get('mappedCandidates') or [] if active(row)]
    nodes=[row for row in registry.get('mapNodes') or [] if active(row)]
    tracks=[r for r in registry.get('tracks') or [] if active(r) and
            since(boundary,r.get('firstModelObservedAt')) and since(boundary,r.get('lastModelObservedAt'))]
    relations=[r for r in registry.get('relations') or [] if active(r) and
               since(boundary,r.get('lastObservedAt')) and r.get('sourceObjectId') not in prior]
    candidates=[]
    for original in registry.get('semanticCandidates') or []:
        if not active(original):
            continue
        # The newest proposal and the last grounded observation can fall
        # on different sides of the boundary. Never inherit the old label.
        grounded=original.get('lastGroundedEvidence') or (original if original.get('groundingValidated') else {})
        proposed=original.get('latestProposal') or (original if not original.get('groundingValidated') else {})
        last=grounded if eligible(grounded) else None
        latest=proposed if eligible(proposed) else None
        if last or latest:
            selected=last or latest
            candidates.append(dict(id=original.get('id'),source=original.get('source'),label=selected.get('label'),
                lastGroundedEvidence=last,latestProposal=latest,groundingValidated=bool(last)))
    scan=registry.get('inventoryEnrichment')
    if not since(boundary,(scan or {}).get('completedAt')):
        scan=None
    counts=Counter(r.get('source') for r in tracks if r.get('source'))
    return {**state,'objects':{**objects,'cameraObservations':camera,'mappedCandidates':mapped},
        'objectRegistry':{**registry,'mapNodes':nodes,'tracks':tracks,'knownTrackCount':len(tracks),
            'knownTrackCountBySource':dict(counts),'relations':relations,'semanticCandidates':candidates,
            'inventoryEnrichment':scan}}


def marker(boundary):
    return {'resetAt':boundary['resetAt'],'scope':'Object observations and associations in the current learning period. A recent world update does not date individual observations. No returned records means unknown coverage.'}


def check_world_reference(state,measurements):
    """Old sensor receipts retain their hashes. Never make an excluded
    registry look like a new or edited observation under its original ID."""
    if not isinstance(measurements,dict):
        return
    if 'objectRegistry' not in measurements and not isinstance(measurements.get('objects'),dict):
        return
    boundary=load(state)
    if boundary and (measurements.get('objectLearning')or{}).get('resetAt')!=boundary['resetAt']:
        raise ValueError('historical object registry outside current learning period')
