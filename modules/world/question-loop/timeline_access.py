"""Navigation over already-authorized receipt metadata. Never open source media."""
from collections import Counter
import re

def _id(x):return isinstance(x,str) and bool(re.fullmatch('[0-9a-f]{64}',x))

def summary(item,offset=0,limit=None):
    if item.get('kind')!='timeline' or not _id(item.get('artifactId')):return
    trace=(item.get('payload')or{}).get('timeline')or{}
    if trace.get('mode')!='selected-frames':return
    data=trace.get('data')or{}
    frames=data.get('frames')or[]
    if not frames or data.get('source')not in item.get('sources',[]):return
    parents=set(item.get('derivedFrom')or[])
    selected=frames[offset:None if limit is None else offset+limit]
    keys=[]
    for frame in selected:
        ids=frame.get('imageIds')or[]
        if not ids or any(not _id(x)or x not in parents for x in ids):return
        keys.extend(ids)
    counts=Counter(f.get('pose','unknown')for f in frames)
    exact=sum('poseObservationId'in f for f in frames)
    links=dict(source=data['source'],timelineId=item['artifactId'],sampledFrames=len(frames),
        exactPoseFrames=exact,poseStates=dict(counts),trackPairs=len(data.get('pairs')or[]),
        indexedFrames=len(selected),indexedImages=len(set(keys)),
        read=dict(tool='sense_reference',args=dict(artifactId=item['artifactId'],offset=offset,
            limit=limit if limit is not None else len(frames))),
        rows='artifact.timeline.observations',
        fields='Each row has observedAt, imageIds and pose. For an exact match it also has poseObservationId. Use an image ID as artifactId in sense_reference. Image availability can expire.',
        meaning='Track pairs compare measured endpoints only.' if data.get('pairs') else
            'No measured displacement. Timing steps and exact pose matches alone do not show movement or stillness.')
    if keys:
        links['firstImageId']=keys[0]
        links['lastImageId']=keys[-1]
    return links

def present(response,items,offset=0,limit=None):
    try:
        index=[]
        for item in items:
            record=summary(item,offset,limit)
            if record:index.append(record)
        if index:return {'access':{'timelines':index},**response}
    except (TypeError,ValueError,AttributeError,KeyError):pass
    return response
