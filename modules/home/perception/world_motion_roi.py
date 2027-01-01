"""Fresh camera-specific world motion priors narrow actual image detector recovery.
Predictions never constitute a detection or pose; low-score candidates need
two independent crop proposals and observed coherent landmarks."""
import datetime as dt,json,math
from pathlib import Path
from rtmdet_person_detector import _iou,_intersection,_area
def timestamp(x):
 try:return dt.datetime.fromisoformat(x.replace('Z','+00:00')).timestamp()
 except (AttributeError,TypeError,ValueError):return None
def valid_box(v):
 return isinstance(v,(tuple,list)) and len(v)==4 and all(isinstance(x,(int,float)) and math.isfinite(x) and 0<=x<=1 for x in v) and v[2]-v[0]>=.015 and v[3]-v[1]>=.03
def parse_expected(data,source,frame_stamp,registration,motion):
 if not isinstance(data,dict) or data.get('schema')!=1 or data.get('timeBasis')!='receiver_arrival':return []
 t=timestamp(frame_stamp);g=timestamp(data.get('generatedAt'))
 if t is None or g is None or not -.15<=t-g<=.55:return []
 src=data.get('sources',{}).get(source,{})
 if src.get('registrationGeneration')!=registration or motion.get('registrationGeneration')!=registration or motion.get('needsRelocalization') or motion.get('status')!='stable':return []
 mo=timestamp(motion.get('observedAt'))
 if mo is None or not -.5<=t-mo<=2.5:return []
 out=[]
 for p in src.get('rois',[]):
  try:
   age=float(p['evidenceAgeMs'])+max(0,(t-g)*1000)
   horizon=float(p['predictionHorizonMs']);conf=float(p['confidence']);b=p['boxNormalized']
   if not valid_box(b) or not math.isfinite(age) or not 0<=age<=1150 or not 0<=horizon<=350 or not .45<=conf<=1:continue
   if not p.get('trackId') or not isinstance(p.get('sourceObservationId'),int) or p['sourceObservationId']<=0:continue
   if p.get('method')!='motion-prior-projected-observed-box':continue
   out.append({'trackId':str(p['trackId']),'boxNormalized':list(map(float,b)),'confidence':conf,'evidenceAgeMs':round(age,1),'predictionHorizonMs':horizon,'sourceObservationId':p['sourceObservationId'],'registrationGeneration':registration,'method':p['method']})
  except (ValueError,TypeError,KeyError):continue
 return sorted(out,key=lambda p:p['confidence'],reverse=True)
def load_expected(path,source,frame_stamp,calibration):
 try:
  data=json.loads(Path(path).read_text());cal=Path(calibration)
  registration=json.loads((cal/(source+'-registration.json')).read_text()).get('registeredAt')
  motion=json.loads((cal/(source+'-motion-state.json')).read_text())
  if not registration:return []
  return parse_expected(data,source,frame_stamp,registration,motion)
 except (OSError,ValueError,TypeError,KeyError):return []
def compatible(a,b):
 return _iou(a,b)>=.15 or _intersection(a,b)/max(1,min(_area(a),_area(b)))>=.48
def expand(b,w,h,scale):
 x0,y0,x1,y1=b;cx=(x0+x1)/2;cy=(y0+y1)/2;bw=(x1-x0)*scale;bh=(y1-y0)*scale
 return max(0,int(cx-bw/2)),max(0,int(cy-bh/2)),min(w,int(cx+bw/2)),min(h,int(cy+bh/2))
def candidates(detector,frame,priors,strong,weak,low=.25,high=.45,max_priors=2):
 h,w=frame.shape[:2];out=[];attempts=[]
 for prior in priors[:max_priors]:
  x0,y0,x1,y1=prior['boxNormalized'];expected=(x0*w,y0*h,x1*w,y1*h)
  if any(compatible(expected,b) for b,_ in strong):
   attempts.append({'trackId':prior['trackId'],'result':'global-strong-observed'});continue
  observations=[]
  for b,score in weak:
   if compatible(b,expected):observations.append((b,score,'global'))
  for scale,tag in ((1.45,'roi-tight'),(2.15,'roi-wide')):
   a,b,c,d=expand(expected,w,h,scale)
   if c-a<24 or d-b<36:continue
   ss,ww=detector.detect(frame[b:d,a:c],min(low,.18),high)
   for box,score in ss+ww:
    x,y,x2,y2=box;q=(x+a,y+b,x2+a,y2+b)
    if (a>0 and x<=2) or (b>0 and y<=2) or (c<w and x2>=c-a-2) or (d<h and y2>=d-b-2):continue
    if compatible(q,expected):observations.append((q,float(score),tag))
  groups=[]
  for box,score,tag in sorted(observations,key=lambda p:p[1],reverse=True):
   g=next((g for g in groups if _iou(box,g[0][0])>=.32 or _intersection(box,g[0][0])/max(1,min(_area(box),_area(g[0][0])))>=.76),None)
   if g is None:groups.append([(box,score,tag)])
   else:g.append((box,score,tag))
  valid=[]
  for group in groups:
   box,score,_=group[0];votes=sorted(set(q[2] for q in group if q[1]>=.18))
   actual_roi=any(v.startswith('roi-') for v in votes)
   if not actual_roi:continue
   if score>=high or (score>=.30 and len(votes)>=2) or (score>=.18 and len(votes)>=2 and prior['confidence']>=.6):
    valid.append({'box':box,'score':score,'kind':'world_motion_roi','prior':prior,'crop_votes':votes,'expected_box':expected})
  if not valid:attempts.append({'trackId':prior['trackId'],'result':'no-independent-image-consensus','actualProposals':len(observations)});continue
  best=max(valid,key=lambda p:p['score'])
  if any(compatible(best['box'],q['box']) for q in out):continue
  out.append(best);attempts.append({'trackId':prior['trackId'],'result':'observed-detector-proposal','score':round(best['score'],3),'votes':best['crop_votes']})
 return out,attempts
def observed_pose_ok(proposal,landmarks,x0,y0,x1,y1,visible,core,partial,upper):
 # Current independent image landmark support must actually lie inside the
 # measured detection and near the predicted ROI. Never return predicted joints.
 good=[l for l in landmarks if min(l.visibility or 0,l.presence or 0)>.50]
 if len(good)<6:return False
 xs=[x0+l.x*(x1-x0) for l in good];ys=[y0+l.y*(y1-y0) for l in good]
 b=(min(xs),min(ys),max(xs),max(ys));det=proposal['box'];expected=proposal['expected_box']
 if _area(b)<25 or not compatible(b,det) or not compatible(b,expected):return False
 center=((b[0]+b[2])/2,(b[1]+b[3])/2)
 margin=.15*max(det[2]-det[0],det[3]-det[1])
 if not det[0]-margin<=center[0]<=det[2]+margin or not det[1]-margin<=center[1]<=det[3]+margin:return False
 score=proposal['score'];votes=len(proposal['crop_votes'])
 if score<.25:return votes>=2 and ((visible>=22 and core>=6) or (partial and upper>=7))
 if score<.30:return votes>=2 and ((visible>=18 and core>=5) or (partial and upper>=6))
 return (visible>=18 and core>=5) or (partial and upper>=6)
def admit_proposal(trackset,proposal):
 # Only reserve a local ID; no track, pose, or evidence is created before image
 # validation. Association does not merge different world person IDs.
 box=proposal['box'];prior_id=proposal['prior']['trackId']
 opts=[(_iou(box,t['box']),i) for i,t in trackset.tracks.items() if t.get('world_track_id',prior_id)==prior_id]
 score,i=max(opts,default=(0,None))
 if score<.20:i=trackset.next_id;trackset.next_id+=1
 return {**proposal,'id':i}
def accept_observed_pose(trackset,proposal,box,now):
 i=proposal['id'];old=trackset.tracks.get(i)
 # This is an actual detector + pose observation backed by independently
 # observed earlier world-track evidence, not a synthetic strong detection.
 anchor=old.get('last_strong') if old else now-proposal['prior']['evidenceAgeMs']/1000
 trackset.tracks[i]={'box':box,'score':proposal['score'],'last_pose':now,'last_strong':anchor,'world_track_id':proposal['prior']['trackId'],'prior_source_observation_id':proposal['prior']['sourceObservationId'],'support_kind':'world-motion-roi-observed'}
 trackset.cache_ids.add(i);return True
