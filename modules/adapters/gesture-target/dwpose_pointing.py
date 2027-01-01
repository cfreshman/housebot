"""On-demand same-frame DWPose supplemental pointing candidates; bounded memory-only raw snapshot reads."""
import time,hashlib,json,sqlite3,datetime as dt,pathlib,sys,numpy as np,cv2
sys.path.insert(0,'D:/HousebotModels/hand-pose-benchmark')
from wholebody_evidence import WholeBody,solve_point,triangulate_hand

def snapshot(state,src,cam,db):
 meta=state/'segmentation-input'/f'{src}.json';file=state/'segmentation-input'/f'{src}.jpg'
 try:
  a=json.loads(meta.read_text());raw=file.read_bytes();b=json.loads(meta.read_text());
  if a!=b or hashlib.sha256(raw).hexdigest()!=a['sha256']:return None
  when=a['observedAt'];at=dt.datetime.fromisoformat(when).timestamp()
  if not 0<=time.time()-at<=1.15:return None
  row=db.execute("select id,observed_at,payload from observations where source=? and kind='pose' and observed_at=? order by id desc limit 1",(src,when)).fetchone()
  if not row:return None
  ident,when,q=row;q=json.loads(q)
  if q.get('camera_motion',{}).get('registrationGeneration')!=cam['registeredAt'] or q.get('camera_motion',{}).get('needsRelocalization'):return None
  poses=[]
  for i,l in enumerate(q.get('poses',[])[:4]):
   if len(l)!=33:continue
   tid=q.get('pose_track_ids',[])[i] if i<len(q.get('pose_track_ids',[])) else None
   candidates=[x for x in q.get('candidates',[]) if x.get('accepted') and x.get('track_id')==tid and x.get('box')]
   if candidates:box=candidates[-1]['box']
   else:
    v=np.array([[x['x'],x['y']] for x in l if min(x.get('visibility') or 0,x.get('presence') or 0)>=.5]);
    if len(v)<6:continue
    lo,hi=v.min(0),v.max(0);pad=(hi-lo)*.08;box=np.r_[lo-pad,hi+pad].tolist()
   poses.append({'observationId':ident,'observedAt':when,'source':src,'_registrationMatched':True,'_camera':cam,'_pose':l,'personIndex':i,'sensorTrackId':tid,'boxNormalized':box})
  if not poses:return None
  return {'stamp':at,'rows':poses,'raw':raw,'id':ident}
 except (OSError,ValueError,KeyError,sqlite3.Error):return None

def supplemental(state,side,functions):
 read_json,pair_frame,arm_from_rig,mapped_candidates,mask_candidates,triangulate_joint,iso=functions
 state=pathlib.Path(state);cal=state/'calibration';room=read_json(state/'station-room.json');arch=read_json(cal/'normal-light-20261227-2212/scan/architectural-wireframe.json');transform=read_json(cal/'reference-display-transform.json')
 if not (room and arch and transform):return {'status':'supplementary_unavailable','reason':'Room calibration unavailable'}
 floor=room.get('room',{}).get('floor',{});plane=floor.get('plane',{});n=np.array(plane.get('normal',[]));d=plane.get('offset');bounds=np.array([q for ring in floor.get('outlines',[]) for q in ring],float)
 if n.shape!=(3,) or d is None or not len(bounds):return {'status':'supplementary_unavailable','reason':'Measured floor unavailable'}
 B=np.array(transform['basis']);lo,hi=bounds[:,[0,2]].min(0),bounds[:,[0,2]].max(0);cams={s:read_json(cal/f'{s}-registration.json') for s in ('living','kitchen')};motion={s:read_json(cal/f'{s}-motion-state.json') for s in cams}
 if any(not c or not c.get('registeredAt') or not motion[s] or motion[s].get('needsRelocalization') or motion[s].get('registrationGeneration')!=c.get('registeredAt') for s,c in cams.items()):return {'status':'supplementary_unavailable','reason':'Current dual camera registration required'}
 from gesture_target import current_registration_valid
 if not current_registration_valid(state,cams,time.time()):return {'status':'supplementary_unavailable','reason':'Current registration alignment unverified'}
 masks={s:read_json(state/'segmentation'/f'{s}.json') for s in cams};db=sqlite3.connect((state/'observations.sqlite').as_uri()+'?mode=ro',uri=True,timeout=.5);model=None;attempted=set();results=[];pairCount=0;armCount=0;handCount=0;start=time.perf_counter()
 try:
  while time.perf_counter()-start<(0.85 if pairCount else 0.35) and pairCount<2:
   A,H=[snapshot(state,s,cams[s],db) for s in ('living','kitchen')]
   if not A or not H:time.sleep(.035);continue
   pair=(A['id'],H['id']);skew=abs(A['stamp']-H['stamp'])*1000
   if pair in attempted or skew>180:time.sleep(.025);continue
   attempted.add(pair);matches=pair_frame(A['rows'],H['rows'],B,n,d,lo,hi)
   if not matches:time.sleep(.03);continue
   if model is None:model=WholeBody(threads=2)
   pairCount+=1
   for a,b,z in matches[:2]:
    outputs=[]
    for snap,obs in ((A,a),(H,b)):
     img=cv2.imdecode(np.frombuffer(snap['raw'],dtype=np.uint8),cv2.IMREAD_COLOR);rgb=cv2.cvtColor(img,cv2.COLOR_BGR2RGB);box=np.array(obs['boxNormalized'])*[rgb.shape[1],rgb.shape[0],rgb.shape[1],rgb.shape[0]];outputs.append(model.predict(rgb,box))
    for s in ('left','right') if side=='either' else (side,):
     ids=(5,7,9) if s=='left' else (6,8,10);mpids=(11,13,15) if s=='left' else (12,14,16);points=[solve_point(outputs[0]['body17'][k],outputs[1]['body17'][k],cams['living'],cams['kitchen'],B,threshold=.55,maxerr=18,maxgap=.32) for k in ids]
     if any(q is None for q in points):continue
     armCount+=1;new={'joints':dict(z['rigPose']['joints'])};new['joints'].update({s+'_'+str(k):q['point'] for k,q in enumerate(points)});arm=arm_from_rig(new,s,n)
     hand=triangulate_hand(outputs[0],outputs[1],cams['living'],cams['kitchen'],B,s,skew,cams['living']['registeredAt'],cams['kitchen']['registeredAt']);handCount+=bool(hand)
     if not arm:continue
     arm['method']='supplementary DWPose two-view model-supported arm; raw score not observed visibility';arm['maximumReprojectionPx']=max(q['maxReprojectionPx'] for q in points);arm['minimumModelScoreRaw']=min(q['minimumModelScoreRaw'] for q in points);arm['independentlyObservedMediaPipeArm']=all(triangulate_joint(k,a,b,B) is not None for k in mpids)
     if hand and hand['indexDirection']:
      from gesture_target import angle
      if angle(hand['indexDirection'],arm['direction'])<35:arm['direction']=hand['indexDirection'];arm['origin']=hand['handJoints'][8]['point'];arm['method']='supplementary DWPose two-view hand index extension; model support and geometry, visibility not independently calibrated';arm['coneDegrees']=12.;arm['handGeometrySupported']=True
     mapped=mapped_candidates(arm,arch.get('objects',[]));sr={'living':a,'kitchen':b};maskHits=[];limit=mapped[0]['distanceRoomUnits'] if mapped and mapped[0]['insideContour'] else 12.
     for src,c in cams.items():maskHits.extend(mask_candidates(arm,src,c,masks[src],min(A['stamp'],H['stamp']),B,sr,max_distance=limit))
     results.append({'arm':arm,'mappedCandidates':mapped,'cameraMaskCandidates':maskHits,'sourceObservationIds':[a['observationId'],b['observationId']],'observedAt':iso(min(A['stamp'],H['stamp'])),'receiverArrivalSkewMs':round(skew,1),'personKey':[a['sensorTrackId'],b['sensorTrackId']]})
   # A second already-existing snapshot is only useful when the first yielded a direction candidate.
   if not results:break
   time.sleep(.04)
 finally:db.close()
 if not results:return {'status':'no_supplementary_pointing_direction','actualPairsConsidered':pairCount,'modelSupportedCompleteArms':armCount,'modelSupportedHands3D':handCount,'processingMs':round((time.perf_counter()-start)*1000),'limitations':'No extended credible arm direction in exact current snapshot pair; no raw images retained.'}
 candidate=results[-1];candidate['status']='ambiguous_target' if candidate['mappedCandidates'] or candidate['cameraMaskCandidates'] else 'gesture_no_mapped_target';candidate['evidenceAgeMs']=round((time.time()-dt.datetime.fromisoformat(candidate['observedAt']).timestamp())*1000);candidate['current']=candidate['evidenceAgeMs']<=1100;candidate['actualPairsConsidered']=pairCount;candidate['modelSupportedCompleteArms']=armCount;candidate['modelSupportedHands3D']=handCount;candidate['processingMs']=round((time.perf_counter()-start)*1000);candidate['limitations']='Supplementary model-supported geometry only. Raw SimCC score is not observed visibility; never upgrades to an inferred intent or action. No raw images retained.'
 return candidate
