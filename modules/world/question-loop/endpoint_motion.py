"""Relative map displacement from two measured shoulder and hip positions."""
import numpy as np

def compare(earlier,later):
    ends=[np.array([r['shoulderCenterXYZ'],r['hipCenterXYZ']],float)for r in (earlier,later)]
    deltas=ends[1]-ends[0];center=deltas.mean(axis=0)
    agreement=float(np.dot(*deltas));scale=np.linalg.norm(deltas,axis=1)
    cosine=float(agreement/np.prod(scale)) if np.prod(scale)>0 else None
    total=float(np.linalg.norm(center))
    residual=earlier['largestRayMiss']+later['largestRayMiss']
    mid=(earlier['shoulderToHip']+later['shoulderToHip'])/2
    return dict(centerDeltaXYZ=np.round(center,6).tolist(),magnitude=round(total,6),
                centerDeltaInTorsoLengths=round(total/mid,4)if mid>0 else None,
                shoulderHipCosine=round(cosine,5)if cosine is not None else None,
                shoulderHipAgree=agreement>0,combinedMaxMiss=round(float(residual),6),
                exceedsCombinedMiss=total>residual)


NOTE=('Two camera-time brackets, each with a conditional torso center. Both local pose streams '
      'linked consecutive observations. A track can be wrong. Direction agreement and ray miss '
      'describe the measurement geometry, not identity, an intervening path, speed or a physical action.')

def _edgekey(frames,row):
    return tuple((frames[i]['poseObservationId'],track)for i,track in zip(row['frames'],row['localTracks']))

def track_changes(trace,selected,*,addresses=True):
    from sample_lineage import us
    scope=trace['scope'];data=trace['data'];frames=data['frames'];pairs=data['pairs']
    starts={_edgekey(frames,p):j for j,p in enumerate(pairs)if p['status']=='conditional'}
    links=[]
    for name in scope:
        arcs={}
        for edge in selected[name]['pairs']:
            left,right=edge['poseObsIds'];tag=edge['localTrack']
            arcs[left,tag]=((right,tag),edge)
        links.append(arcs)
    measured=[]
    for start,i in starts.items():
        if not all(z in arc for arc,z in zip(links,start)):continue
        matched=[arc[z]for arc,z in zip(links,start)]
        end=tuple(z[0]for z in matched)
        if end not in starts:continue
        j=starts[end]
        p,q=pairs[i],pairs[j]
        earlier=[frames[k]for k in p['frames']];later=[frames[k]for k in q['frames']]
        if any(x['source']!=y['source'] or x['registrationSha256']!=y['registrationSha256']
            or x['mapTransformSha256']!=y['mapTransformSha256'] or x['units']!=y['units']
            for x,y in zip(earlier,later)):continue
        one=[us(x['observedAt']) for x in earlier];two=[us(x['observedAt'])for x in later]
        if max(one)>=min(two):continue
        shift=compare(p,q)
        measured.append(dict(earlierPair=i,laterPair=j,units=earlier[0]['units'],
            mapTransformSha256=earlier[0]['mapTransformSha256'],
            imageIds=[[x['imageIds'][0]for x in step]for step in (earlier,later)]if addresses else None,
            observedAt=[[x['observedAt']for x in step]for step in (earlier,later)],
            sourceIntervalsMs=[r[1]['sourceDeltaMs']for r in matched],
            elapsedReceiverRangeMs=[(min(two)-max(one))/1000,(max(two)-min(one))/1000],
            **shift))
    if measured:
        data['displacements']=measured
        trace['counts']['displacements']=len(measured)
    return trace

def representative(shifts):
    return max(shifts,key=lambda r:(r['shoulderHipAgree']and r['exceedsCombinedMiss'],r['magnitude']))

