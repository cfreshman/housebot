"""Search measured changes without reacquiring a sample or interpreting a sound."""
from pathlib import Path
from collections import Counter,defaultdict
from dataclasses import replace
import json,time,math
from bisect import bisect_left,insort
import sound_shifts as shifts
import sensory_workspace as sw
import sample_lineage as sl
from statistics import median

NOTE='Nominal microphone callback time, not the source, speaker, activity or capture time of another device. dBFS describes recorded digital level, not room sound pressure. A coverage gap has no acoustic interpretation.'
def spans(runs,left,right):
    bands=[];holes=[];cursor=left;intervals=[]
    for i,run in enumerate(runs):
        x,y=run.bounds();lo=max(x,left);hi=min(y,right)
        if hi<=lo:continue
        bands.append(dict(startAt=shifts.iso(lo),endAt=shifts.iso(hi),sampleCount=run.last-run.first,windows=len(run.windows),
                     boundary=run.cause,maxCallbackResidualMs=round(run.jitter,3),cadenceOnlyJoins=run.cadence))
        intervals.append((lo,hi))
    for lo,hi in sorted(intervals):
        if lo>cursor+shifts.NS:holes.append([cursor,lo])
        cursor=max(cursor,hi)
    if right>cursor+shifts.NS:holes.append([cursor,right])
    return dict(status='partial'if holes and bands else 'observed'if bands else 'unavailable',
             intervals=bands,gaps=[[shifts.iso(a),shifts.iso(b)]for a,b in holes],
             gapSeconds=round(sum(b-a for a,b in holes)/1e9,6),sampleRate=shifts.RATE)
def search(state,start,end,*,detailed=False,spacing=3.,through=None,source='pc-mic'):
    if end<=start or not math.isfinite(start+end):raise ValueError('invalid observation window')
    # A query may include dates outside retention. Describe the missing portion, never scan it.
    now=time.time()
    left=max(start,now-shifts.retention(state,shifts.ring.AUDIO_RETENTION))
    records=[];all_changes=[]
    for i,r in enumerate(shifts.runs(state,left,min(end,now),through,source) if left<min(end,now)else ()):
        if r is None:continue
        found=shifts.detect(r.sound);records.append(replace(r,sound=None))
        for event in found:
            ns=r.instant(r.first+event['centerSample'])
            all_changes.append(dict(event,ns=ns,part=i))
    status=spans(records,shifts.ring._audio_ns(start),shifts.ring._audio_ns(end))
    # Select local peaks over nonoverlapping listening windows. A second view keeps every candidate.
    ranked=sorted(all_changes,key=lambda z:(-z['salience'],z['ns']))
    kept=[];times=defaultdict(list)
    for e in ranked:
        series=times[e['part']];at=e['ns'];j=bisect_left(series,at)
        if not detailed and any(abs(at-s)<spacing*1e9 for s in series[max(0,j-1):j+1]):continue
        insort(series,at);kept.append(e)
    meta=dict(requestedStart=shifts.ring.iso(start),requestedEnd=shifts.ring.iso(end),
         detected=len(ranked),separated=len(kept),coverage=status,algorithm=shifts.VERSION,
         spacingSeconds=0 if detailed else spacing,kindCounts=dict(Counter(e['kind']for e in kept)))
    return records,kept,meta
def extract(state,run,event,duration):
    # Use the original clock origin, never form a second origin from a shorter set of callbacks.
    from bisect import bisect_right
    import numpy as np
    u=event['centerSample']+run.first
    n=max(1,round(duration*shifts.RATE))
    lo=max(run.first,u-n//2);hi=min(run.last,lo+n);lo=max(run.first,hi-n)
    first=max(0,bisect_right(run.offsets,lo)-1);last=bisect_right(run.offsets,hi-1)
    keys=run.windows[first:last]
    data=shifts.ring.samples(state,run.source,keys[0][0]-.01,keys[-1][0]+.01,'audio-window')
    lookup={(t,m['sha256']):b for t,m,b in data}
    if any(z not in lookup for z in keys):raise ValueError('retained audio has expired')
    chunks=[]
    for pos,key in enumerate(keys,first):
        offset=run.offsets[pos]
        stop=run.offsets[pos+1] if pos+1<len(run.offsets)else hi
        chunks.append(lookup[key][2*(max(lo,offset)-offset):2*(min(stop,hi)-offset)])
    pcm=np.frombuffer(b''.join(chunks),dtype='<i2')
    if len(pcm)!=hi-lo:raise ValueError('inconsistent audio selection')
    subset=replace(run,first=lo,last=hi,sound=pcm)
    return shifts.event_clip(state,subset,u-lo,duration)

def store_event(state,db,allowed,run,event,coverage,position):
    import media_reference
    src=run.source;sw._scope([src],allowed)
    instant=shifts.iso(event['ns'])
    body={k:v for k,v in event.items()if k not in ('part','ns','frame','centerSample')}
    body.update(observedAt=instant,sampleIndex=position,sampleRate=coverage['sampleRate'],
                sampleCount=coverage['sampleCount'],algorithm=shifts.VERSION,analysisWindowMs=40,stepMs=20,
                maxCallbackResidualMs=round(run.jitter,3))
    left=coverage['actualStartAt'];right=coverage['actualEndAt'];iv=dict(startAt=left,endAt=right)
    rid=sw._sha(['retained-sound-change',src,coverage,body])
    req=sw.envelope('sound-change',rid,[src],right,interval=iv)
    with sw.connection(state,True)as c:
        audio=sw.add(c,req,'audio','sound',dict(coverage=coverage),source=src,observed_at=right,interval=iv,
            sampleRate=coverage['sampleRate'],sampleCount=coverage['sampleCount'],sampleSha256=coverage['sha256'],
            basis='Retained microphone samples only. Sound origin is unknown.')
        obj=sw.add(c,req,'sound-change','change',dict(change=body),source=src,parents=[audio['artifactId']],
            observed_at=right,interval=iv,acousticChange=body,basis=NOTE)
        req['observations']=[sw.compact(obj),sw.compact(audio)]
        req['evidenceIds']=[*obj['evidenceIds'],*audio['evidenceIds']]
        result=sw.finish(c,req,NOTE)
    if db:sw._new_evidence(db,state,[obj,audio],allowed)
    return dict(**body,source=src,senseRequestId=rid,artifactId=obj['artifactId'],evidenceIds=obj['evidenceIds'],
               inspectCameras=dict(kind='together',artifactId=obj['artifactId']),
               interval=iv,original=dict(artifactId=audio['artifactId'],format='original'))
