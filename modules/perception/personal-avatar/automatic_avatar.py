"""Automatic local anonymous personalized-avatar evidence. No manual pose or identity attribution."""
from canonical_avatar import *
import uuid
AUTO=STATE/'personal-avatar-candidates'
CONTROL=AUTO/'automatic-control.json'
STATUS=AUTO/'automatic-status.json'
def quality_reason(J,rig,h):
    if not all(k in J for k in ('pelvis','neck','left_0','right_0')):return 'missing-torso-joints'
    if rig.get('matchedJoints',0)<8:return 'insufficient-matched-joints'
    if abs(rig.get('arrivalSkewMs',999))>180:return 'stereo-arrival-skew'
    if rig.get('medianReprojectionPx',999)>25:return 'pose-reprojection'
    if h.get('mesh',{}).get('vertexCount',0)<30:return 'insufficient-hull-vertices'
    return None
def descriptor(J):
    B=body_basis(J)
    if B is None:return None
    A=np.stack(B,axis=1);j=J['pelvis'];parts=[B[2],j/2]
    for _,a,b in LINKS:
        q=unit(J[b]-J[a]) if a in J and b in J else None
        parts.append((A.T@q)*.35 if q is not None else np.zeros(3))
    return np.concatenate(parts)
def read_count(path):
    try:doc=read(path);return len(doc) if isinstance(doc,list) else 0
    except Exception:return 0
def main():
    AUTO.mkdir(parents=True,exist_ok=True)
    counts=collections.Counter();current=None;currentID=None;observedTrack=None;lastSeen=0;lastSample=0;lastDesc=None
    tracks={};rings={s:collections.deque(maxlen=8) for s in ('living','kitchen')};imageRings={s:collections.deque(maxlen=4) for s in ('living','kitchen')};rigRing=collections.deque(maxlen=12)
    samples=[];seen=set();lastStatus=0;dest=None;state="starting";reason="awaiting-evidence"
    B=np.array(read(STATE/'calibration/reference-display-transform.json')['basis']);db=sqlite3.connect((STATE/'observations.sqlite').as_uri()+'?mode=ro',uri=True,timeout=.15)
    # Total historic local anonymous evidence remains separate. Capacity measured, never silently deletes.
    total=sum(read_count(p) for p in AUTO.glob('auto*/selected-samples.json'));sessionCount=len(list(AUTO.glob('auto*/selected-samples.json')))
    def status(force=False):
        nonlocal lastStatus
        now=time.time()
        if not force and now-lastStatus<3:return
        lastStatus=now
        atomic(STATUS,{'schema':1,'at':dt.datetime.fromtimestamp(now,dt.timezone.utc).isoformat(),'state':state,'reason':reason,'activeAnonymousTrack':currentID,'activeSession':current,'sessionSelectedSamples':len(samples),'totalSelectedSamples':total,'anonymousSessionCount':sessionCount,'counts':dict(counts),'identityAttribution':'none; separate track sessions','rawFrameRetention':False,'displayPromotion':False})
    def finalize():
        nonlocal dest,current,currentID,samples,seen,lastDesc,lastSample
        if dest is not None:
            atomic(dest/'status.json',{'state':'stopped','selectedSamples':len(samples),'colorPairedSamples':sum(bool(q['colorFrameReceipts']) for q in samples),'identityAttribution':'anonymous only','canonicalDisplayChanged':False})
        dest=None;current=None;currentID=None;samples=[];seen=set();lastDesc=None;lastSample=0
        rigRing.clear()
        for ring in list(rings.values())+list(imageRings.values()):ring.clear()
    try:
        while (read(CONTROL) or {}).get('enabled') is True:
            now=time.time();health=read(STATE/'perception-health.json') or {};room=read(STATE/'station-room.json') or {};hull=read(STATE/'person-hulls.json') or {};guard=read(STATE/'camera-registration-validity.json') or {}
            # Numeric readiness remains inexpensive even when compute is busy.
            ts=[t for t in room.get('trackedPositions',[]) if t.get('confirmed') and t.get('observationState')=='observed' and -.5<=now-stamp((t.get('rigPose') or {}).get('observedAt'))<=.8]
            if len(ts)!=1:
                state='waiting';reason='no-unique-confirmed-observed-track';counts[reason]+=1
                rigRing.clear()
                for ring in list(rings.values())+list(imageRings.values()):ring.clear()
                observedTrack=None
                if current and now-lastSeen>3:finalize()
                status();time.sleep(.35);continue
            t=ts[0];tid=str(t.get('trackId') or '');r=t.get('rigPose') or {}
            if not tid:time.sleep(.35);continue
            if currentID and tid!=currentID:finalize()
            if observedTrack!=tid:
                rigRing.clear()
                for ring in list(rings.values())+list(imageRings.values()):ring.clear()
                observedTrack=tid
            lastSeen=now
            if total>=1000 or sessionCount>=100:
                state='waiting';reason='local-evidence-capacity-reached';status();time.sleep(3);continue
            if health.get('ram',{}).get('availableMiB',0)<2200 or health.get('cpu',{}).get('utilizationPct',100)>80:
                state='waiting';reason='resource-headroom';counts[reason]+=1;status();time.sleep(.7);continue
            g=guard.get('sources',{}) if -.5<=now-stamp(guard.get('updatedAt'))<=2 else {}
            if not all(g.get(src,{}).get('validForWorldGeometry') for src in ('living','kitchen')):
                state='waiting';reason='camera-registration';counts[reason]+=1;status();time.sleep(.3);continue
            ids=r.get('sourceObservationIds') or [];gens=r.get('registrationGenerations') or []
            if r.get('space')=='room-absolute, two-view triangulated' and len(ids)==2 and len(gens)==2 and not any(q[0]==ids and q[1]==gens for q in rigRing):
                rigRing.append((ids,gens,r))
            while rigRing and now-stamp(rigRing[0][2].get('observedAt'))>1:rigRing.popleft()
            # Exact mask/image pairing only, while unique selected observed person.
            for src,ring in rings.items():
                f=current_mask(STATE,src,db,now,g)
                if f and not any(v['id']==f['id'] for v in ring):ring.append(f)
                while ring and now-ring[0]['stamp']>1:ring.popleft()
                ir=imageRings[src];meta=read(STATE/'segmentation-input'/f'{src}.json') or {};iat=meta.get('observedAt')
                if iat and -.5<=now-stamp(iat)<=1 and not any(q[0]==iat for q in ir):
                    img=exact_image(STATE,src,iat)
                    if img:ir.append((iat,img))
                while ir and now-stamp(ir[0][0])>1:ir.popleft()
            h=next((q for q in hull.get('bodies',[]) if str(q.get('trackId'))==tid and -.5<=now-stamp(q.get('observedAt'))<=.7),None)
            if h is None:
                state='waiting';reason='exact-stereo-hull';counts[reason]+=1;status();time.sleep(.12);continue
            ids=h.get('sourceObservationIds') or [];gens=h.get('registrationGenerations') or []
            matched=next((q[2] for q in rigRing if q[0]==ids and q[1]==gens and q[2].get('observedAt')==h.get('observedAt')),None)
            if not matched or len(ids)!=2 or len(gens)!=2 or any(g[src].get('registrationGeneration')!=gen for src,gen in zip(('living','kitchen'),gens)):
                state='waiting';reason='exact-rig-mask-generation-match';counts[reason]+=1;status();time.sleep(.12);continue
            rawj=dict(matched.get('filteredJoints') if matched.get('filteredAt')==matched.get('observedAt') and matched.get('filteredJoints') else matched.get('joints',{}))
            # Exact same derived-observed joint merge used by the native hull producer, never predicted joints.
            if matched.get('filteredAt')==matched.get('observedAt'):
                for k,v in (matched.get('displayJoints') or {}).items():
                    if matched.get('jointStates',{}).get(k)=='derived-observed':rawj[k]=v
            J={k:np.asarray(v,float) for k,v in rawj.items() if np.shape(v)==(3,) and np.isfinite(v).all()}
            bad=quality_reason(J,matched,h)
            if bad:state='waiting';reason=bad;counts[reason]+=1;status();time.sleep(.15);continue
            if len(samples)>=60:
                state='collecting';reason='session-sample-cap';status();time.sleep(.7);continue
            d=descriptor(J)
            if d is None or (lastDesc is not None and np.linalg.norm(d-lastDesc)<.12) or now-lastSample<2 or tuple(ids) in seen:
                state='collecting';reason='redundant-observation';counts[reason]+=1;status();time.sleep(.2);continue
            # Do not create a session folder until first actual useful geometry is measured.
            P=unpack(h['mesh']);b=canonical(P,J)
            if not b or sum(len(x['cells']) for x in b.values())<15:
                state='waiting';reason='insufficient-observed-surface';counts[reason]+=1;status();time.sleep(.15);continue
            if current is None:
                current='auto'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d%H%M%S')+uuid.uuid4().hex[:6];currentID=tid;dest=AUTO/current;dest.mkdir();sessionCount+=1
            views=[];hashes=[]
            for src,oid,gen in zip(('living','kitchen'),ids,gens):
                f=next((f for f in rings[src] if f['id']==oid and f['generation']==gen),None)
                if not f:continue
                pair=next((q[1] for q in imageRings[src] if q[0]==f['observedAt']),None)
                if pair is None:continue
                im,sha=pair;m=match_mask(J,f,B)
                if not m:continue
                mask=decode_mask(m['mask']);views.append((im,mask,f['camera']));hashes.append({'source':src,'sourceObservationId':oid,'frameSha256':sha,'observedAt':f['observedAt'],'generation':gen})
            colors=color_vertex_samples(P,views,B) if views else None
            item={'sourceObservationIds':ids,'registrationGenerations':gens,'observedAt':h['observedAt'],'trackId':tid,'appearanceEpoch':current,'identityAttribution':'none','method':h['method'],'colorFrameReceipts':hashes,'canonicalJoints':canonical_joints(J),'restReferenceScore':rest_score(J),'bones':compress(b,colors)}
            samples.append(item);seen.add(tuple(ids));lastDesc=d;lastSample=now;total+=1;counts['selected']+=1;counts['color-paired']+=bool(hashes)
            atomic(dest/'selected-samples.json',samples);candidate=model(samples);ref=max(samples,key=lambda x:x['restReferenceScore'])
            P0,C0,F0=make_evidenced_mesh(candidate,ref['canonicalJoints'],current)
            candidate['meshEvidence']={'referenceSourceObservationIds':ref['sourceObservationIds'],'vertexCount':len(P0),'faceCount':len(F0),'onlyRepeatedObservedCells':True,'unknownAreasLeftOpen':True,'appearanceEpoch':current}
            if write_mesh(dest/'canonical-observed-surface.ply',P0,C0,F0):candidate['meshEvidence']['file']='canonical-observed-surface.ply'
            atomic(dest/'canonical-shape-candidate.json',candidate);atomic(dest/'status.json',{'state':'collecting','selectedSamples':len(samples),'colorPairedSamples':sum(bool(x['colorFrameReceipts']) for x in samples),'identityAttribution':'anonymous only','canonicalDisplayChanged':False})
            state='collecting';reason='selected-measured-observation';status(True);time.sleep(.25)
    finally:
        finalize();db.close();state='stopped';reason='explicit-control-disabled';status(True)
if __name__=='__main__':main()
