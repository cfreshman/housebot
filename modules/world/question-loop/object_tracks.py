"""ByteTrack on explicitly selected existing video evidence; generic objects only."""
import sys,time,math
from pathlib import Path
from statistics import median
from collections import defaultdict
import numpy as np
import sensory_workspace as sw
from frame_timeline import identity
from segment_inference_libre import request,instances,MODEL_ID,MODEL_SHA256
RUNTIME=Path(__file__).resolve().parents[1]/'standard-object-tracking-stage'/'runtime'
TRACKER='Roboflow trackers 2.7.2 ByteTrack'
BASIS='Image-space track hypotheses on actual sampled exposures from one camera and one transport/decoder epoch. Masks are actual detector outputs. A track ID is local to this selected clip, not a person, persistent object identity, 3D position, or observed motion between samples.'

def run(state,db,store,args,allowed):
    video=sw.read_item(store,args['artifactId'],allowed_sources=allowed,known_at=args.get('knownAt'))
    if video.get('kind')!='video':raise ValueError('select one exact video artifact from sense_history samples')
    source=video['source'];sw._scope([source],allowed)
    # The exact video, released detector and tracker version define reusable prior work.
    # Reopening the clip does not manufacture a later observation or rerun the same detector.
    with sw.connection(store) as c:
        cached=c.execute("select id from artifacts where json_extract(doc,'$.kind')='object-track-hypotheses' and json_extract(doc,'$.payload.sourceVideoArtifactId')=? and json_extract(doc,'$.payload.tracker')=? and json_extract(doc,'$.payload.detector.sha256')=? limit 1",(video['artifactId'],TRACKER,MODEL_SHA256)).fetchone()
    if cached:
        artifact=sw.read_item(store,cached[0],allowed_sources=allowed);p=artifact['payload']
        if db:sw._new_evidence(db,store,[artifact],allowed)
        return dict(status='ok',sources=[source],sourceArtifactId=video['artifactId'],artifactId=artifact['artifactId'],senseRequestId=artifact['senseRequestId'],evidenceIds=artifact['evidenceIds'],frameCount=len(p['frames']),tracks=p['tracks'],frames=p['frames'],unsupported=p['unsupported'],tracker=TRACKER,trackerMs=0.,detectorMs=0.,basis=BASIS,newObservation=False,reused=True,recordedAt=artifact['recordedAt'])
    members=[sw.read_item(store,x,allowed_sources=allowed,known_at=args.get('knownAt')) for x in video['derivedFrom']]
    if not members or any(x['kind']!='image' or x['source']!=source for x in members):raise ValueError('invalid video frame members')
    # Keep camera source timestamps and transport epochs explicit. Never substitute receiver time for missing PTS.
    groups=[];unsupported=[]
    for item in members:
        v=item['payload'].get('view') or {};key=identity(v)
        if key is None:
            unsupported.append(dict(imageArtifactId=item['artifactId'],reason='exact source PTS unavailable'));continue
        if not groups or groups[-1][0][:2]!=key[:2]:groups.append((key,[]))
        part=groups[-1][1]
        if part and key[2]<=part[-1][0][2]:
            unsupported.append(dict(imageArtifactId=item['artifactId'],reason='non-increasing source PTS'));continue
        part.append((key,item))
    sys.path.insert(0,str(RUNTIME))
    from trackers import ByteTrackTracker
    from supervision import Detections
    tracks=[];frame_rows=[];elapsed=0.;total_model=0.;labels={};parent_ids=[video['artifactId']]
    source_model=dict(model=MODEL_ID,revision='libreyolo-1.10.0',sha256=MODEL_SHA256,backend='CPU')
    for group_index,(_,members) in enumerate(groups):
        if len(members)<2:
            unsupported.extend(dict(imageArtifactId=i['artifactId'],reason='single source-clock exposure') for _,i in members);continue
        deltas=[float(b[0][2]-a[0][2]) for a,b in zip(members,members[1:])]
        fps=1/median(deltas);tracker=ByteTrackTracker(frame_rate=fps);origin=members[0][0][2];group_tracks=defaultdict(list)
        for key,item in members:
            with sw.connection(store) as c:view,raw=sw._load(c,item,allowed,state=state)
            if view.get('derivation',{}).get('format') in ('overlay','map','crop'):raise ValueError('original source frame required')
            reply=request(view,raw,state=state);masks=instances(reply);total_model+=reply['elapsedMs']
            # Store exact source raster and mask evidence using the existing provider. No new capture or entity creation.
            seg=sw.store_segments(store,db,view,raw,masks,source_model,allowed,[item['artifactId']]);mask_rows=[x for x in seg['observations'] if x['type']=='mask' and x.get('label')!='person']
            parent_ids.extend(x['artifactId'] for x in mask_rows)
            for r in mask_rows:labels.setdefault(r['label'],len(labels))
            xy=np.asarray([r['bounds'] for r in mask_rows],dtype=np.float32).reshape((-1,4))
            det=Detections(xyxy=xy,confidence=np.asarray([r['confidence'] for r in mask_rows],np.float32),class_id=np.asarray([labels[r['label']] for r in mask_rows],np.int32),data={'row':np.arange(len(mask_rows),dtype=np.int32)})
            timestamp=float(key[2]-origin);t=time.perf_counter();output=tracker.update(det,timestamp=timestamp);elapsed+=(time.perf_counter()-t)*1000
            offered=[]
            for idx,tid in zip(output.data.get('row',[]),output.tracker_id if output.tracker_id is not None else []):
                if not 0<=int(idx)<len(mask_rows):raise RuntimeError('tracker detection row mismatch')
                r=mask_rows[int(idx)];entry=dict(maskArtifactId=r['artifactId'],label=r['label'],confidence=r['confidence'],bounds=r['bounds'],trackId=None if int(tid)<0 else str(group_index)+':'+str(int(tid)),sourcePts={'numerator':key[2].numerator,'denominator':key[2].denominator},imageArtifactId=item['artifactId'])
                offered.append(entry)
                if entry['trackId'] is not None:group_tracks[entry['trackId']].append(entry)
            frame_rows.append(dict(imageArtifactId=item['artifactId'],segmentationRequestId=seg['senseRequestId'],sourceClock={'transportEpoch':key[0],'decoderEpoch':key[1],'secondsNumerator':key[2].numerator,'secondsDenominator':key[2].denominator},sourceTimeFromRunStart=timestamp,detectorCount=len(mask_rows),trackedCount=sum(r['trackId'] is not None for r in offered),detections=offered))
        tracks.extend(dict(trackId=tid,observations=members,labels=sorted(set(m['label'] for m in members)),sampledFrameCount=len(members)) for tid,members in sorted(group_tracks.items()))
    if not frame_rows:return dict(status='unavailable',reason='No comparable retained source-clock frame sequence',sources=[source],sourceArtifactId=video['artifactId'],unsupported=unsupported,newObservation=False)
    rid=sw._sha(['generic-object-tracks-v1',TRACKER,MODEL_SHA256,video['artifactId'],[(f['imageArtifactId'],f['segmentationRequestId']) for f in frame_rows]])
    interval=video['interval'];req=sw.envelope('object-track-hypotheses',rid,[source],interval['endAt'],interval=interval)
    payload=dict(tracker=TRACKER,detector=source_model,sourceVideoArtifactId=video['artifactId'],frames=frame_rows,tracks=tracks,unsupported=unsupported,basis=BASIS)
    with sw.connection(store,True) as c:
        artifact=sw.add(c,req,'object-track-hypotheses','bytetrack',payload,source=source,parents=parent_ids,interval=interval,observed_at=interval['endAt'],basis=BASIS)
        req['observations']=[sw.compact(artifact)];req['evidenceIds']=artifact['evidenceIds'];sw.finish(c,req,BASIS)
    if db:sw._new_evidence(db,store,[artifact],allowed)
    return dict(status='ok',sources=[source],sourceArtifactId=video['artifactId'],artifactId=artifact['artifactId'],senseRequestId=rid,evidenceIds=artifact['evidenceIds'],frameCount=len(frame_rows),tracks=tracks,frames=frame_rows,unsupported=unsupported,tracker=TRACKER,trackerMs=round(elapsed,3),detectorMs=round(total_model,3),basis=BASIS,newObservation=False)
