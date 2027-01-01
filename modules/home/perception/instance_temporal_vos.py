"""Evidence-backed per-camera video instance association and mask propagation."""
import cv2, numpy as np, math, time
cv2.setNumThreads(1)
W,H=480,270
CONFIRM_SECONDS=3.0
MAX_CONSISTENCY_GAP=6.0
ESTABLISHED_TTL=10.0
STATIC_TTL=60.0
def lifetime(t):return STATIC_TTL if t.get("known_static") else ESTABLISHED_TTL

def gray(jpeg):
 im=cv2.imdecode(np.frombuffer(jpeg,np.uint8),cv2.IMREAD_GRAYSCALE)
 return None if im is None else cv2.resize(im,(W,H),interpolation=cv2.INTER_AREA)
def mask(polys):
 m=np.zeros((H,W),np.uint8)
 for p in polys:
  a=np.asarray(p,np.float32)
  if a.ndim==2 and a.shape[1]==2 and len(a)>=3:cv2.fillPoly(m,[np.rint(a*np.array([W-1,H-1])).astype(np.int32)],255)
 return m
def iou(a,b):
 inter=np.count_nonzero((a>0)&(b>0));union=np.count_nonzero((a>0)|(b>0))
 return inter/max(1,union)
def bbox(m):
 x,y,w,h=cv2.boundingRect(m)
 return [round(x/W,6),round(y/H,6),round((x+w)/W,6),round((y+h)/H,6)] if w and h else None
def polys(m):
 cs,_=cv2.findContours(m,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
 out=[]
 for c in cs:
  if cv2.contourArea(c)<8:continue
  p=cv2.approxPolyDP(c,1.0,True).reshape(-1,2)
  if len(p)>=3:out.append([[round(float(x)/(W-1),6),round(float(y)/(H-1),6)] for x,y in p])
 return out
def photometric(old,new,region):
 idx=region>0
 if idx.sum()<40:return False,999.,999.
 d=new[idx].astype(np.float32)-old[idx].astype(np.float32);d-=np.median(d)
 a=np.abs(d);med=float(np.median(a));p90=float(np.percentile(a,90))
 return med<=8 and p90<=28,med,p90
def affine_flow(old,new,region=None):
 pts=cv2.goodFeaturesToTrack(old,maxCorners=100,qualityLevel=.012,minDistance=4,mask=region)
 if pts is None or len(pts)<6:return None
 p1,st,_=cv2.calcOpticalFlowPyrLK(old,new,pts,None,winSize=(17,17),maxLevel=2)
 if p1 is None:return None
 p0,s0,_=cv2.calcOpticalFlowPyrLK(new,old,p1,None,winSize=(17,17),maxLevel=2)
 if p0 is None:return None
 ok=(st[:,0]>0)&(s0[:,0]>0)&(np.linalg.norm((p0-pts)[:,0,:],axis=1)<1.4)
 if ok.sum()<6:return None
 m,inl=cv2.estimateAffinePartial2D(pts[ok,0],p1[ok,0],method=cv2.RANSAC,ransacReprojThreshold=2.1)
 if m is None or inl is None:return None
 n=int(inl.sum());ratio=float(inl.mean());coverage=len(set((int(x//(W/4)),int(y//(H/4))) for x,y in pts[ok,0][inl.ravel()>0]));scale=math.hypot(m[0,0],m[1,0]);shift=math.hypot(m[0,2],m[1,2])
 if n<6 or ratio<.6 or not .80<=scale<=1.25 or shift>W*.20:return None
 return m,n,ratio,shift,coverage
def static_change_evidence(reference,current,region):
 if reference is None or current is None or np.count_nonzero(region)<40:return False,{}
 ok,med,p90=photometric(reference,current,region)
 # Positive visual change, not absence of a model detection. The median
 # correction discounts ordinary exposure variation on a stationary object.
 changed=med>24 or (med>12 and p90>52)
 return changed,{'medianPhotoError':med,'p90PhotoError':p90}
def propagate(old,new,region):
 if old is None or new is None:return None
 flow=affine_flow(old,new,cv2.erode(region,np.ones((3,3),np.uint8)))
 if flow:
  m,n,ratio,shift,coverage=flow
  warped=cv2.warpAffine(region,m,(W,H),flags=cv2.INTER_NEAREST)
  oldwarped=cv2.warpAffine(old,m,(W,H))
  good,med,p90=photometric(oldwarped,new,warped)
  if good and .65<=np.count_nonzero(warped)/max(1,np.count_nonzero(region))<=1.5:
   return warped,{'method':'optical-flow','inliers':n,'inlierRatio':round(ratio,3),'shiftPx480':round(shift,2),'medianPhotoError':med,'p90PhotoError':p90}
 good,med,p90=photometric(old,new,region)
 if good and med<=4 and p90<=13:
  return region.copy(),{'method':'photometric-static','medianPhotoError':med,'p90PhotoError':p90}
 return None
class VideoInstances:
 def __init__(self,source):
  self.source=source;self.tracks={};self.next_id=1;self.previous=None;self.prev_stamp=None;self.generation=None
 def reset(self):
  self.tracks={};self.previous=None;self.prev_stamp=None
 def step(self,detections,jpeg,stamp,stable,generation,hard_reset=False):
  start=time.monotonic();cur=gray(jpeg);now=stamp
  if cur is None:return [],{'reset':'no actual frame'}
  reset=None
  if hard_reset or generation!=self.generation:
   self.reset();reset='camera-motion-or-generation'
  elif not stable or self.prev_stamp is None or not 0<now-self.prev_stamp<=1.2:
   self.previous=None;self.prev_stamp=None # temporarily no propagation, retain dormant identity evidence
  elif self.previous is not None:
   background=np.full((H,W),255,np.uint8)
   for t in self.tracks.values():background[cv2.dilate(t['mask'],np.ones((15,15),np.uint8))>0]=0
   global_flow=affine_flow(self.previous,cur,background)
   if global_flow and global_flow[1]>=30 and global_flow[4]>=8 and global_flow[3]>8:
    self.reset();reset='observed-global-image-shift'
  self.generation=generation
  predicted={};created=0;associations=0;suppressed=[]
  for i,t in list(self.tracks.items()):
   if now-t['last_detection']>lifetime(t):
    del self.tracks[i];continue
   if stable and self.previous is not None and t.get('mask_at')==self.prev_stamp:
    p=propagate(self.previous,cur,t['mask'])
    if p:predicted[i]=p
  dm=[mask(d['contoursNormalized']) for d in detections]
  pairs=[]
  for j,d in enumerate(detections):
   if np.count_nonzero(dm[j])<12:continue
   for i,t in self.tracks.items():
    pm=predicted.get(i,(t['mask'],None))[0]
    ov=iou(pm,dm[j]);same=d['classId']==t['classId']
    if same and stable and t.get('known_static') and t.get('reference_mask') is not None:ov=max(ov,iou(t['reference_mask'],dm[j]))
    age=now-t['last_detection']
    if (same and ov>=(.45 if age>2 else .20)) or (not same and ov>=(.81 if age>2 else .67)):
     recency=max(0,1-(now-t['last_detection'])/2)
     pairs.append((ov+(.18 if same else 0)+.08*recency,i,j,ov,same))
  pairs.sort(reverse=True);takenI=set();takenJ=set();matched={}
  for score,i,j,ov,same in pairs:
   if i in takenI or j in takenJ:continue
   takenI.add(i);takenJ.add(j);matched[j]=i;associations+=1
  out=[]
  emitted=[]
  for j,d in sorted(enumerate(detections),key=lambda q:(q[0] not in matched,-q[1]['confidence'])):
   if np.count_nonzero(dm[j])<12:continue
   if any(iou(dm[j],dm[k])>=.76 for k in emitted):continue
   emitted.append(j)
   i=matched.get(j)
   if i is None:
    i=self.next_id;self.next_id+=1;created+=1
    self.tracks[i]={'classId':d['classId'],'label':d['label'],'labelCandidate':None,'labelVotes':0,'first':now}
   t=self.tracks[i];takenI.add(i)
   if d['classId']!=t['classId']:
    if t['labelCandidate']==d['classId']:t['labelVotes']+=1
    else:t['labelCandidate']=d['classId'];t['labelVotes']=1
    if t['labelVotes']>=3:t['classId']=d['classId'];t['label']=d['label'];t['labelVotes']=0;t['labelCandidate']=None
   else:t['labelVotes']=0;t['labelCandidate']=None
   last=t.get('last_detection');intervals=t.setdefault('model_intervals',[]);gap=now-last if last is not None else None
   if not intervals or gap is None or gap>MAX_CONSISTENCY_GAP:intervals.append({'first':now,'last':now,'observations':1})
   else:intervals[-1]['last']=now;intervals[-1]['observations']+=1
   t['model_intervals']=intervals[-32:];interval=intervals[-1];t['consistent_model_seconds']=max(0.,interval['last']-interval['first'])
   if stable and not t.get('confirmed') and t['consistent_model_seconds']>=CONFIRM_SECONDS and interval['observations']>=3:t['confirmed']=True;t['confirmed_at']=now
   prior_mask=t.get('reference_mask')
   stationary=bool(stable and prior_mask is not None and iou(prior_mask,dm[j])>=.55)
   votes=t.get('stationary_votes',0)+1 if stationary else 0
   t.update(mask=dm[j],mask_at=now,last_detection=now,confidence=d['confidence'],hits=t.get('hits',0)+1,stationary_votes=votes,reference_mask=dm[j].copy(),reference_gray=cur.copy());t['positive_change_streak']=0;t['vos_absent_streak']=0;t['last_visible_evidence']=now
   t['known_static']=bool((t.get('known_static') and stable and prior_mask is not None and iou(prior_mask,dm[j])>=.35) or (t.get('confirmed',False) and votes>=2))
   out.append({**d,'trackId':i,'label':t['label'],'classId':t['classId'],'observedLabel':d['label'],'observedClassId':d['classId'],'provenance':'model-observed','observedDetectionAt':now,'knownStatic':t['known_static'],'confirmationStatus':'established' if t.get('confirmed') else 'tentative','propagation':None})
  # Known stationary objects retain a visible, explicitly inferred contour
  # for >=5s on absent/weak model detections. Actual change/occlusion or
  # invalid camera motion can suppress it; absence alone cannot.
  for i,t in self.tracks.items():
   if i in takenI or not stable:continue
   age=now-t['last_detection'];known=bool(t.get('known_static'))
   limit=STATIC_TTL if known else ESTABLISHED_TTL if t.get("confirmed") else 1.3
   if age>limit:continue
   changed,evidence=static_change_evidence(t.get('reference_gray'),cur,t.get('reference_mask',t['mask'])) if known else (False,{})
   t['positive_change_streak']=t.get('positive_change_streak',0)+1 if changed else 0
   if changed and t['positive_change_streak']>=2:
    suppressed.append({'trackId':i,'reason':'positive-local-change-or-occlusion','evidence':evidence,'visualSuppressionConfirmed':True});continue
   if i in predicted and not changed:
    pm,evidence=predicted[i];provenance='video-propagated';t['last_visible_evidence']=now
   elif known:
    pm=t.get('reference_mask',t['mask']);provenance='static-prior-held'
    evidence={'method':'known-stationary-last-observed-contour','noPositiveChangeEvidence':not changed,'briefUncertainLocalChange':bool(changed),**evidence}
   else:continue
   if any(iou(pm,dm[j])>.35 for j in range(len(dm))):
    suppressed.append({'trackId':i,'reason':'overlap-with-current-observed-mask','visualSuppressionConfirmed':True});continue
   pp=polys(pm);bb=bbox(pm)
   if not pp or not bb:continue
   if provenance=='video-propagated':t['mask']=pm;t['mask_at']=now
   out.append({'id':'propagated-'+str(i),'trackId':i,'label':t['label'],'classId':t['classId'],'confidence':round(t['confidence']*math.exp(-age/(60 if known else 6)),4),'bboxNormalized':bb,'maskPixels':int(np.count_nonzero(pm)),'contoursNormalized':pp,'provenance':provenance,'observedDetectionAt':t['last_detection'],'knownStatic':known,'confirmationStatus':'established' if t.get('confirmed') else 'tentative','propagation':evidence})
  self.previous=cur;self.prev_stamp=now
  return out,{'modelObserved':sum(x['provenance']=='model-observed' for x in out),'propagated':sum(x['provenance']=='video-propagated' for x in out),'staticHeld':sum(x['provenance']=='static-prior-held' for x in out),'knownStatic':sum(bool(x.get('knownStatic')) for x in out),'suppressed':suppressed,'trackCount':len(self.tracks),'created':created,'associated':associations,'reset':reset,'temporalMs':round((time.monotonic()-start)*1000,2)}




 def evidence(self,now,instances,suppressed,stable):
  visible={x['trackId']:x for x in instances};reasons={x['trackId']:x for x in suppressed};result=[]
  for i,t in self.tracks.items():
   observed=t['last_detection'];ttl=lifetime(t);confirmed=bool(t.get('confirmed'));current=visible.get(i);reason=reasons.get(i);known=bool(t.get('known_static'))
   if not stable:visual='registration-unverified'
   elif current:visual=current.get('provenance','unverified-2d')
   elif reason:visual='occluded-or-changed'
   else:visual='not-currently-observed'
   state='tentative' if not confirmed else 'currently-observed' if visual=='model-observed' else 'visually-supported' if visual=='video-propagated' else 'last-known-may-be-occluded'
   result.append({'trackId':i,'label':t['label'],'classId':t['classId'],'confirmationStatus':'established' if confirmed else 'tentative','confirmedAt':t.get('confirmed_at'),'firstModelObservedAt':t['first'],'lastModelObservedAt':observed,'modelObservations':t.get('hits',0),'modelObservationIntervals':t.get('model_intervals',[]),'consistentModelObservedSeconds':round(t.get('consistent_model_seconds',0),3),'confirmedDurationSeconds':round(max(0,now-t['confirmed_at']),3) if confirmed else None,'lastVisibleEvidenceAt':t.get('last_visible_evidence'),'existenceState':state,'existenceUntil':observed+ttl,'lastModelAgeSeconds':round(max(0,now-observed),3),'visualState':visual,'visualReason':reason,'knownStatic':known,'ttlSeconds':ttl})
  return result
