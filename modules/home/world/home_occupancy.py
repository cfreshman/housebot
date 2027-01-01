"""Anonymous expected home count from observed doorway passage, not identity or absence."""
import argparse, collections, datetime as dt, hashlib, json, math, os, pathlib, tempfile, time
def stamp(x):
    try:return float(x) if isinstance(x,(int,float)) else dt.datetime.fromisoformat(x.replace('Z','+00:00')).timestamp()
    except (TypeError,ValueError,AttributeError):return None
def iso(t):return dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat()
def fresh(x,now,limit=2):return x is not None and -.5<=now-x<=limit
def load(p):
    try:return json.loads(p.read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):return {}
def inside(x,z,poly):
    result=False
    for a,b in zip(poly,poly[1:]+poly[:1]):
        if (a[1]>z)!=(b[1]>z) and x<(b[0]-a[0])*(z-a[1])/(b[1]-a[1])+a[0]:result=not result
    return result
def graph_projection(world):
    g=world.get('graph') or {};poly=[[p[0],p[2]] for p in g.get('floorPolygon',[]) if len(p)==3]
    ports=[]
    for p in g.get('portals',[]):
        # Explicit learned semantic external entrance; never infer from null zone alone.
        if p.get('kind') not in ('entrance','external-entrance','exterior-door') or p.get('crossingEligible') is not True:continue
        sides=p.get('zoneSides');seg=p.get('floorSegmentXZ')
        if not isinstance(sides,list) or len(sides)!=2 or sides.count(None)!=1 or not isinstance(seg,list) or len(seg)!=2:continue
        a,b=seg;length=math.dist(a,b)
        if length<=.1:continue
        ports.append({'id':p['id'],'label':p.get('label'),'segment':seg,'insideSign':1 if sides[1] is not None else -1,'length':length})
    return {'version':g.get('version'),'polygon':poly,'portals':ports}
def signed(port,p):
    a,b=port['segment'];x,z=p
    dx,dz=b[0]-a[0],b[1]-a[1];L=port['length']
    return (dx*(z-a[1])-dz*(x-a[0]))/L*port['insideSign'],((x-a[0])*dx+(z-a[1])*dz)/(L*L)
def evidence(row,guards,now):
    if row.get('confirmed') is not True or row.get('observationState')!='observed':return None
    t=stamp(row.get('observedAt'));p=row.get('position')
    if not fresh(t,now) or not isinstance(p,list) or len(p)!=3 or not all(isinstance(n,(int,float)) and math.isfinite(n) for n in p):return None
    rig=row.get('rigPose') or {};regs=rig.get('sourceRegistration')
    if not isinstance(regs,dict) or not regs:
        sources=row.get('sources') or [row.get('source')];generations=rig.get('registrationGenerations') or []
        regs=dict(zip(sources,generations))
    if not regs:return None
    old_optics=[]
    for source,gen in regs.items():
        guard=guards.get(source,{})
        if guard.get('validForWorldGeometry') is True and guard.get('registrationGeneration')==gen:continue
        # Only the exact independently measured prior-optics SINGLE-view pose receipt.
        # General registration remains invalid for other geometry and later samples.
        pt=stamp(guard.get('poseGeometryObservedAt'));ceiling=stamp(guard.get('validForPoseGeometryThrough'));sha=guard.get('poseGeometryVerifiedOldFrameSha')
        sources=row.get('sources') or [row.get('source')]
        allowed=(len(regs)==1 and row.get('source')==source and sources==[source] and guard.get('validForPoseGeometry') is True and guard.get('poseGeometryRegistrationGeneration')==gen and pt is not None and ceiling is not None and abs(pt-t)<1e-6 and t<=ceiling and guard.get('poseGeometryPreviousEpoch') and isinstance(sha,str) and len(sha)==64 and all(c in '0123456789abcdefABCDEF' for c in sha))
        if not allowed:return None
        old_optics.append({'source':source,'observedAt':iso(t),'registrationGeneration':gen,'previousEpoch':guard['poseGeometryPreviousEpoch'],'verifiedOldFrameSha':sha,'validThrough':iso(ceiling)})
    receipts=rig.get('sourceObservationIds') or [row.get('observationId')]
    if not receipts or any(x is None for x in receipts):return None
    quality=str(row.get('quality') or '')
    stereo=len(regs)>=2 and ('triangulated' in quality.lower())
    foot=row.get('footLandmarks') or 0
    # For single-view passage confirmation, reject learned partial-body depth and require actual foot observations.
    reliable=stereo or ('camera-floor intersection' in quality and isinstance(foot,(int,float)) and foot>=2 and not row.get('partialLocalization'))
    return dict(t=t,pos=[p[0],p[2]],receipts=receipts,registrations=regs,quality=quality,reliable=reliable,footLandmarks=foot,oldOptics=old_optics)
def bbox_iou(a,b):
    u=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
    return u/max(1e-9,(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-u)
def native_receipt(source,f,m,now):
    at=stamp(f.get('observedAt'));poses=f.get('poseLandmarks');raw=f.get('detections')
    if f.get('source')!=source or not fresh(at,now,2) or not isinstance(poses,list) or not isinstance(raw,int) or raw<0 or raw!=len(poses):return None
    exact=m.get('source')==source and m.get('observedAt')==f.get('observedAt') and m.get('poseAcceptedCount')==raw and m.get('observationId') is not None
    distinct=[]
    if exact:
        for item in m.get('masks') or []:
            tid=item.get('trackId');q=item.get('quality') or {};box=q.get('maskBoxNormalized');idx=item.get('personIndex')
            if tid is None or not isinstance(idx,int) or not 0<=idx<len(poses) or not isinstance(box,list) or len(box)!=4 or not all(isinstance(v,(int,float)) and math.isfinite(v) and 0<=v<=1 for v in box) or box[2]<=box[0] or box[3]<=box[1]:continue
            if q.get('landmarkSupport',0)<.6 or q.get('visibleLandmarks',0)<8:continue
            if any(tid==x['trackId'] or idx==x['personIndex'] or bbox_iou(box,x['box'])>=.25 for x in distinct):continue
            distinct.append({'trackId':tid,'personIndex':idx,'box':box})
    # One observed pose is enough for a visible lower bound of one. More requires
    # same exact native receipt + separate observed masks/local IDs, never count raw duplicate.
    count=min(raw,max(1,len(distinct))) if raw else 0
    return {'observedAt':f.get('observedAt'),'sha256':f.get('sha256'),'count':count,'rawCount':raw,'observationId':m.get('observationId') if exact else None,'registrationGeneration':m.get('registrationGeneration') if exact else None,'distinctTrackIds':[x['trackId'] for x in distinct],'independence':'exact-distinct-masks' if exact and len(distinct)>=2 else 'single-body-lower-bound' if raw else 'no-current-pose'}
class Count:
    def __init__(self,saved=None):
        self.s=saved or {'expectedCount':None,'lastConfirmedCrossing':None,'lastObservationAt':None,'acceptedCrossings':[],'entryCount':0,'exitCount':0,'coverageUnknown':True}
        self.hist={};self.trackSide={};self.unresolved=0;self.multiProof={}
    def apply_correction(self,report,now):
        # Explicit owner report is a separate evidence channel, never a measured crossing.
        if not isinstance(report,dict) or report.get('source')!='user-reported' or report.get('kind')!='home-count-correction':return False
        rid=report.get('id');at=stamp(report.get('reportedAt'));n=report.get('expectedCount')
        if not isinstance(rid,str) or not rid or not isinstance(n,int) or isinstance(n,bool) or n<0 or at is None or at>now+.5:return False
        reports=self.s.setdefault('userCorrections',[])
        if any(r.get('id')==rid for r in reports):return False
        previous=self.s.get('lastUserCorrection')
        if previous and at<=(stamp(previous.get('reportedAt')) or 0):return False
        item={k:report[k] for k in ('id','kind','source','reportedAt','expectedCount')};item['previousExpectedCount']=self.s.get('expectedCount');item['note']='Owner-reported count correction; no sensor passage claimed.'
        reports.append(item);self.s['lastUserCorrection']=item;self.s['expectedCount']=n;self.s['baselineAfterCorrection']=n;self.s['pendingEntryCredits']={}
        self.s['crossingCountsAtCorrection']=[self.s['entryCount'],self.s['exitCount']]
        return True
    def apply_estimate_revision(self,review,now):
        # Evidence review can invalidate a previous unsupported *estimate promotion*;
        # this is neither a manual occupancy correction nor a measured physical exit.
        if not isinstance(review,dict) or review.get('kind')!='unsupported-promotion-invalidated' or review.get('source')!='evidence-review':return False
        rid=review.get('id');old=review.get('fromCount');new=review.get('toCount');ids=review.get('sourceObservationIds')
        if not isinstance(rid,str) or not rid or not isinstance(old,int) or not isinstance(new,int) or not 0<=new<old or not isinstance(ids,list) or len(ids)<2:return False
        if self.s.get('expectedCount')!=old or [self.s.get('entryCount'),self.s.get('exitCount')]!=review.get('crossingCounts'):return False
        if review.get('baselineCorrectionId')!=(self.s.get('lastUserCorrection') or {}).get('id'):return False
        revisions=self.s.setdefault('estimateRevisions',[])
        if any(x.get('id')==rid for x in revisions):return False
        record={k:review.get(k) for k in ('id','kind','source','fromCount','toCount','sourceObservationIds','reviewInterval','reason','crossingCounts','baselineCorrectionId')}
        record['appliedAt']=iso(now);self.s['expectedCount']=new;self.s['lastEstimateRevision']=record;revisions.append(record);return True
    def seed_recent(self,w,g,now):
        if self.s['expectedCount'] is not None:return
        if w.get('worldEvidenceFresh') is not True or not fresh(stamp(w.get('asOf')),now):return
        external={p['id'] for p in g['portals']}
        latest_exit=max([stamp(e.get('observedAt')) or 0 for e in w.get('recentEvents',[]) if e.get('kind')=='portal-crossed' and e.get('portalId') in external and e.get('fromZoneId') is not None and e.get('toZoneId') is None]+[0])
        people=sorted(w.get('people',[]),key=lambda p:stamp(p.get('lastConfirmedAt')) or 0,reverse=True)
        for p in people:
            t=stamp(p.get('lastConfirmedAt'));pos=p.get('lastKnownPosition');ev=p.get('lastEvidence') or {}
            if not fresh(t,now,600) or t<=latest_exit or not isinstance(pos,list) or len(pos)!=3 or not ev.get('sourceObservationIds'):continue
            if not inside(pos[0],pos[2],g['polygon']):continue
            self.s['expectedCount']=1;self.s['lastObservationAt']=iso(t)
            self.s['initialSeed']={'basis':'recent anonymous inside observation after latest external-exit candidate; initial count uncertain','observedAt':iso(t),'sourceObservationIds':ev['sourceObservationIds'],'sources':ev.get('sources'),'quality':ev.get('quality')}
            break
    def step(self,room,g,guard,now,feeds=None,masks=None):
        ready=fresh(stamp(room.get('updatedAt')),now) and fresh(stamp(guard.get('updatedAt')),now) and len(g['polygon'])>=3
        guards=guard.get('sources',{}) if ready else {}
        observed=[];all_seen=[]
        if ready:
            for row in room.get('trackedPositions',[]):
                ev=evidence(row,guards,now);ident=(row.get('trackRunId'),row.get('trackId'))
                if not ev or not all(ident):continue
                all_seen.append((ident,ev))
                if inside(*ev['pos'],g['polygon']):observed.append((ident,ev))
                for port in g['portals']:
                    if not ev['reliable']:continue
                    d,u=signed(port,ev['pos'])
                    # Finite doorway and two distinct observed stable samples on either side.
                    if abs(d)<.18 or abs(d)>1.8 or not -.1<=u<=1.1:continue
                    side=1 if d>0 else -1
                    # Do not mistake internal room/coverage change for external crossing.
                    if (side==1)!=inside(*ev['pos'],g['polygon']):continue
                    key=(ident,port['id'])
                    h=self.hist.get(key)
                    fingerprint=json.dumps([port['segment'],ev['registrations']],sort_keys=True)
                    if not h or h['fingerprint']!=fingerprint or ev['t']-h['last']>1.2:
                        h={'fingerprint':fingerprint,'last':ev['t'],'samples':[],'stable':None};self.hist[key]=h
                    if h['samples'] and ev['receipts']==h['samples'][-1]['receipts']:continue
                    if ev['t']<h['last']:continue
                    h['last']=ev['t'];sample=dict(ev,side=side,d=d,u=u)
                    h['samples']=[v for v in h['samples'] if ev['t']-v['t']<=3][-12:]+[sample]
                    same=[]
                    for v in reversed(h['samples']):
                        if v['side']!=side:break
                        same.append(v)
                    if len(same)<2 or same[0]['t']-same[-1]['t']<.15:continue
                    old=h['stable'];h['stable']=sample
                    if not old or old['side']==side or ev['t']-old['t']>3:continue
                    fraction=abs(old['d'])/(abs(old['d'])+abs(d));crossU=old['u']+fraction*(u-old['u'])
                    if not 0<=crossU<=1:continue
                    direction='entry' if side==1 else 'exit'
                    rid=hashlib.sha256(json.dumps([port['id'],ident,old['receipts'],same[0]['receipts'],direction],sort_keys=True).encode()).hexdigest()[:32]
                    if any(x['id']==rid for x in self.s['acceptedCrossings']):continue
                    if self.trackSide.get(key)==side:continue
                    self.trackSide[key]=side
                    event={'id':rid,'direction':direction,'portalId':port['id'],'observedAt':iso(ev['t']),'anonymousTrack':list(ident),'graphVersion':g['version'],'beforeReceipts':old['receipts'],'afterReceipts':[v['receipts'] for v in reversed(same)],'cameraRegistrations':ev['registrations'],'beforeSignedDistance':round(old['d'],3),'afterSignedDistance':round(d,3),'quality':ev['quality'],'evidence':'sustained observed finite external-door traversal'}
                    n=self.s['expectedCount']
                    if direction=='entry':
                        credit_key=json.dumps(list(ident),separators=(',',':'))
                        credit=self.s.setdefault('pendingEntryCredits',{}).pop(credit_key,None)
                        covered=credit is not None and 0<=ev['t']-credit<=3
                        self.s['expectedCount']=(n or 0)+(0 if covered else 1);self.s['entryCount']+=1
                        event['alreadyCountedByInsideObservation']=bool(covered)
                    else:
                        if n is not None:self.s['expectedCount']=max(0,n-1)
                        self.s['exitCount']+=1
                    event['countBefore']=max(0,(n or 0)-1) if direction=='entry' and event.get('alreadyCountedByInsideObservation') else n
                    event['countAfter']=self.s['expectedCount'];event['countBasis']='estimated anonymous home count before/after actual confirmed external passage, not exact census'
                    event['beforeOldOpticsReceipt']=old.get('oldOptics') or []
                    event['afterOldOpticsReceipts']=[v.get('oldOptics') or [] for v in reversed(same)]
                    self.s['lastConfirmedCrossing']=event;self.s['acceptedCrossings'].append(event)
        # Spatially overlapping current aliases are not independent people. Count only distinct simultaneous inside observations.
        unique=[]
        for ident,ev in sorted(observed,key=lambda x:x[1]['t'],reverse=True):
            if all(math.dist(ev['pos'],other[1]['pos'])>=.55 for other in unique):unique.append((ident,ev))
        provisional_inside=len(unique)
        camera_counts={};camera_receipts={};camera_raw_counts={}
        for source,f in (feeds or {}).items():
            rec=native_receipt(source,f,(masks or {}).get(source,{}) or {},now)
            camera_counts[source]=rec['count'] if rec else None;camera_raw_counts[source]=rec['rawCount'] if rec else None
            if rec:camera_receipts[source]=dict(rec,geometryEligible=bool(guards.get(source,{}).get('validForWorldGeometry')))
        # Distinct provisional 3D roots from different cameras are NOT proven people.
        # A durable promotion above one requires repeated, exact same-camera distinct
        # mask/local-ID support with actual world tracks from that source receipt.
        visible=1 if provisional_inside else 0
        proofs=[]
        for source,rec in camera_receipts.items():
            oid=rec.get('observationId');n=rec['count'];at=stamp(rec['observedAt'])
            compatible=[(ident,ev) for ident,ev in unique if source in ev['registrations'] and ev['registrations'][source]==rec.get('registrationGeneration') and oid in ev['receipts']]
            supported=min(n,len(compatible))
            if supported<2 or rec['independence']!='exact-distinct-masks':continue
            key=(source,tuple(sorted(map(str,rec['distinctTrackIds']))))
            prior=self.multiProof.get(key)
            if prior is None or at-prior['last']>1.5:prior={'first':at,'last':at,'ids':[oid]};self.multiProof[key]=prior
            elif oid not in prior['ids']:prior['last']=at;prior['ids'].append(oid);prior['ids']=prior['ids'][-8:]
            if len(prior['ids'])>=3 and at-prior['first']>=.4:
                visible=max(visible,supported);proofs.append({'source':source,'count':supported,'observationIds':prior['ids'],'trackIds':rec['distinctTrackIds'],'basis':'repeated exact distinct same-camera observed masks and mapped inside tracks'})
        self.multiProof={k:v for k,v in self.multiProof.items() if now-v['last']<=2}
        credits=self.s.setdefault('pendingEntryCredits',{})
        if visible:
            old_count=self.s['expectedCount'] or 0
            self.s['expectedCount']=max(old_count,visible);self.s['lastObservationAt']=iso(max(x[1]['t'] for x in unique))
            if visible>old_count:
                self.s['lastObservedPromotion']={'fromCount':old_count,'toCount':visible,'observedAt':self.s['lastObservationAt'],'worldSourceObservationIds':[e['receipts'] for _,e in unique],'independenceProofs':proofs,'basis':'confirmed inside body' if visible==1 else 'independent observed distinct bodies'}
            # A first inside observation can raise the count before the second stable
            # inside sample confirms external passage. Credit only a track with actual
            # pending outside-side evidence, preventing count++ twice for the same return.
            increase=max(0,visible-old_count)
            possible=[(ident,ev) for ident,ev in unique if any(k[0]==ident and h.get('stable',{}).get('side')==-1 for k,h in self.hist.items() if h.get('stable'))]
            for ident,ev in possible[:increase]:
                credits[json.dumps(list(ident),separators=(',',':'))]=ev['t']
        self.s['pendingEntryCredits']={k:t for k,t in credits.items() if now-t<=3}
        # Native camera pose receipts remain valid 2D evidence even when world registration
        # is held. Do not sum cameras: the same body may appear in both. A fused observed
        # distinct track set can establish additional people; otherwise max(single-source)
        # is the conservative visible lower bound, not an exact cross-camera identity count.
        native=[x for x in camera_counts.values() if x is not None]
        visible_union=max([visible if ready else 0]+native) if native or ready else None
        visible_status='deduplicated-fused-plus-native-lower-bound' if native else 'world-only' if ready else 'unavailable'
        self.hist={k:v for k,v in self.hist.items() if now-v['last']<=5}
        self.trackSide={k:v for k,v in self.trackSide.items() if k in self.hist}
        return {'schema':1,'asOf':iso(now),'worldEvidenceFresh':ready,'expectedCount':self.s['expectedCount'],'expectedCountStatus':'uninitialized' if self.s['expectedCount'] is None else 'user-reported-baseline' if self.s.get('lastUserCorrection') and self.s.get('expectedCount')==self.s.get('baselineAfterCorrection') and [self.s['entryCount'],self.s['exitCount']]==self.s.get('crossingCountsAtCorrection') else 'estimated-from-user-baseline' if self.s.get('lastUserCorrection') else 'estimated-initial-unknown','lastUserCorrection':self.s.get('lastUserCorrection'),'visibleConfirmedCount':visible_union,'observedInsideCount':visible if ready else None,'visibleCountStatus':visible_status,'cameraVisibleCounts':camera_counts,'cameraVisibleRawCounts':camera_raw_counts,'cameraVisibleReceipts':camera_receipts,'provisionalInsideHypotheses':provisional_inside if ready else None,'insideIndependenceProofs':proofs,'lastObservedPromotion':self.s.get('lastObservedPromotion'),'lastEstimateRevision':self.s.get('lastEstimateRevision'),'graphVersion':g['version'],'externalPortals':[p['id'] for p in g['portals']],'lastConfirmedCrossing':self.s['lastConfirmedCrossing'],'lastObservationAt':self.s['lastObservationAt'],'initialSeed':self.s.get('initialSeed'),'entryCount':self.s['entryCount'],'exitCount':self.s['exitCount'],'unresolvedCrossingCandidates':self.unresolved,'coverageUnknown':True,'note':'Anonymous count estimate, initial occupancy and unobserved crossings unknown. No decrement for camera loss, track churn, internal zones or absence. Observed inside may increase the estimate. An external exit requires supported finite-door passage, not a camera coverage transition.'}
def atomic(p,obj):
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,separators=(',',':')),encoding='utf-8')
    for i in range(5):
        try:os.replace(tmp,p);return True
        except PermissionError:time.sleep(.012)
    return False
def main():
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);a=p.parse_args();s=pathlib.Path(a.state)
    saved=s/'home-occupancy-ledger.json';model=Count(load(saved) or None);g=graph_projection(load(s/'zone-world-state.json'));last=0;prior=None
    while True:
        now=time.time()
        model.apply_correction(load(s/'home-occupancy-correction.json'),now)
        model.apply_estimate_revision(load(s/'home-occupancy-estimate-review.json'),now)
        if now-last>=10:
            w=load(s/'zone-world-state.json')
            if w.get('graph'):g=graph_projection(w);model.seed_recent(w,g,now)
            model.unresolved=sum(1 for e in w.get('recentEvents',[]) if e.get('kind')=='portal-crossed' and e.get('portalId') in [p['id'] for p in g['portals']] and e.get('fromZoneId')!=e.get('toZoneId'))
            last=now
        status=model.step(load(s/'station-room.json'),g,load(s/'camera-registration-validity.json'),now,{source:load(s/'feeds'/f'{source}.json') for source in ('living','kitchen')},{source:load(s/'person-masks'/f'{source}.json') for source in ('living','kitchen')})
        # Durable count/event state precedes publication. Fresh status may still refresh when count is unchanged.
        durable=json.dumps(model.s,separators=(',',':'))
        if durable!=prior:
            if atomic(saved,model.s):prior=durable
            else:time.sleep(.25);continue
        atomic(s/'home-occupancy.json',status)
        time.sleep(.25)
if __name__=='__main__':main()


