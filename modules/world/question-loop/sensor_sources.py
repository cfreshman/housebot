"""Report only declared inputs. A capability list cannot establish participation."""
from datetime import datetime
def extract(measurements):
    found=[];stamps=[]
    def named(row):
        if not isinstance(row,dict):return
        if isinstance(row.get('source'),str) and row['source']:found.append(row['source'])
        if isinstance(row.get('sources'),list):found.extend(n for n in row['sources']if isinstance(n,str))
    def note(when):
        try:
            if isinstance(when,str)and datetime.fromisoformat(when.replace('Z','+00:00')).tzinfo:stamps.append(when)
        except ValueError:pass
    named(measurements)
    pose=measurements.get('currentPose') or {}
    for key in ('rawFrames','observations'):
        for row in measurements.get(key) or []:
            if isinstance(row,dict):
                named(row);note(row.get('observedAt') or (row.get('timing')or{}).get('observedAt'))
    current=measurements.get('rawFrame') or {}
    named(current);note(current.get('observedAt'))
    for person in pose.get('people') or []:
        named(person);named(person.get('lastEvidence'));named(person.get('pose'))
    for p in measurements.get('currentAndRecentPeople') or []:named(p.get('lastEvidence'))
    objects=measurements.get('objects')or{}
    if isinstance(objects,dict):
        for item in objects.get('sourceSummary') or []:named(item)
    for item in measurements.get('cameraObservations') or []:
        named(item)
    registry=measurements.get('objectRegistry') or {}
    if isinstance(registry,dict):
        inventory=registry.get('inventory') or {}
        detector=registry.get('detectorInventory') or {}
        for entry in (registry.get('tracks'),inventory.get('groundedLastKnown'),
                      inventory.get('unresolvedProposals'),detector.get('tracks')):
            for item in entry or []:named(item)
        for source,row in (detector.get('sources')or{}).items():
            if row.get('available') and source:found.append(source)
    for ts in (measurements.get('sourceObservedAt'),pose.get('asOf'),measurements.get('asOf')):
        if not stamps:note(ts)
    return list(dict.fromkeys(found)),stamps

def acquisition(item):
    if item.get('kind') in ('pose','sensor-status'):
        body=(item.get('payload')or{}).get('measurements')
        if isinstance(body,dict):return extract(body)[0]
    return None

def correct(public,sources):
    if sources is None:return public
    return {**public,'source':sources[0] if len(sources)==1 else None,'sources':sources,
            'sourceBasis':'Named measurement inputs, potentially from different times.' if sources else
                          'No contributing sensor identified in this result.'}
