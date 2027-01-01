"""Forecast-only optical containment against the same full fitted raster as Station.
Does not change measured-world ray domains or registration validity.
"""
import cv2,numpy as np,math
DIM=np.array([1920.,1080.])

def valid_perimeters(cache,doc):
 return isinstance(doc,dict) and doc.get('schema')==1 and doc.get('source')==cache.get('source') and doc.get('receiptSha256')==cache.get('receiptSha256') and doc.get('mountRevision')==cache.get('mountRevision')

def forecast_fit(broad_uv,broad_valid,perimeters,mode,cache):
 P=np.asarray(broad_uv,float);ok=np.asarray(broad_valid,bool);row=perimeters.get('perimeters',{}).get('3->'+mode,{})
 # Full boundary is estimated from repeated actual fits. Missing/stale evidence
 # can't license an alternate, but remains independent of measurement calibration.
 base={'fits':False,'validPointCount':int(ok.sum()),'pointCount':len(ok),'basis':'full-fitted-raster-repeat-uncertainty'}
 if not valid_perimeters(cache,perimeters) or not row.get('boundaryEstimated') or len(row.get('outline',[]))<40:return {**base,'reason':'full-boundary-proof-unavailable'}
 try:
  e=cache['entries'][mode]['lensModel'];margin=float(row['maxDiscrepancyPx'])+float(e['heldoutP90Px']);outline=np.asarray(row['outline'],float)*DIM
  if not math.isfinite(margin) or margin<=0 or not np.isfinite(outline).all():raise ValueError('boundary')
 except (KeyError,TypeError,ValueError):return {**base,'reason':'boundary-uncertainty-unavailable'}
 if not np.all(ok):return {**base,'boundaryMarginPx':margin,'reason':'forecast-outside-broad-image'}
 outline=outline.astype(np.float32).reshape(-1,1,2);pix=P*DIM
 # All predicted points must fit; direct curved boundary, not rectangular support.
 # Native projection samples are numeric, the min signed distance measures actual
 # forecast clearance relative to observed fit-repeat/model error.
 dist=min(cv2.pointPolygonTest(outline,(float(v[0]),float(v[1])),True) for v in pix)
 return {**base,'fits':bool(dist>=margin),'minClearancePx':float(dist),'boundaryMarginPx':margin,'insideEstimatedRaster':bool(dist>=0),'reason':'predicted-body-and-measured-boundary-uncertainty-fit' if dist>=margin else 'predicted-body-crosses-fitted-frame' if dist<0 else 'predicted-body-within-measured-edge-uncertainty'}

def current_inside_native(feed,epoch,cache,perimeters,source,mode):
 import datetime as dt,time
 modes=('3','0','4','2');out={'nextRequestedMode':None,'currentInsideNextLens':None,'currentInsideNextLensEvidence':None}
 if mode not in modes or mode=='2':return out
 nxt=modes[modes.index(mode)+1];out['nextRequestedMode']=nxt
 if not valid_perimeters(cache,perimeters) or epoch.get('phase')!='settled' or str(epoch.get('requestedMode'))!=mode or feed.get('source')!=source:return out
 row=perimeters.get('perimeters',{}).get(mode+'->'+nxt,{})
 try:
  when=dt.datetime.fromisoformat(feed['observedAt']).timestamp();start=dt.datetime.fromisoformat(epoch['firstFreshFrameAt']).timestamp();assert -.5<=time.time()-when<=1.5 and when>=start
  outline=np.asarray(row['outline'],float)*DIM;assert row.get('boundaryEstimated') and len(outline)>=40
  poses=feed.get('poseLandmarks',[]);assert poses and len(poses)==feed.get('detections')
  pts=[]
  for pose in poses:
   v=[]
   for q in pose:
    if isinstance(q,list) and len(q)>=3 and all(isinstance(a,(int,float)) and math.isfinite(a) for a in q[:3]) and q[2]>=.5 and 0<=q[0]<=1 and 0<=q[1]<=1:v.append(q[:2])
    elif isinstance(q,dict) and min(q.get('visibility',0),q.get('presence',0))>=.5 and 0<=q.get('x',-1)<=1 and 0<=q.get('y',-1)<=1:v.append([q['x'],q['y']])
   if len(v)<5:return out
   pts.extend(v)
  contour=outline.astype(np.float32).reshape(-1,1,2);pixel=np.asarray(pts)*DIM;clear=min(cv2.pointPolygonTest(contour,(float(x),float(y)),True) for x,y in pixel)
  out.update(currentInsideNextLens=bool(clear>=0),currentInsideNextLensEvidence={'observedAt':feed['observedAt'],'sourceSha256':feed.get('sha256'),'epoch':epoch['epoch'],'boundaryReceiptSha256':perimeters['receiptSha256'],'poseCount':len(poses),'observedJointCount':len(pts),'minimumClearancePx':float(clear),'basis':'actual-observed-native-visible-joints; no future/dwell/margin gate'})
 except (KeyError,TypeError,ValueError,AssertionError):pass
 return out
if __name__=='__main__':
 t=np.linspace(0,1,15,endpoint=False);o=np.array([(x,.1) for x in t]+[(.9,y) for y in t]+[(1-x,.9) for x in t]+[(.1,1-y) for y in t]);o[:,0]=np.clip(o[:,0],.1,.9);o[:,1]=np.clip(o[:,1],.1,.9)
 c={'source':'x','receiptSha256':'sha','mountRevision':'m','entries':{'0':{'lensModel':{'heldoutP90Px':3}}}};d={'schema':1,'source':'x','receiptSha256':'sha','mountRevision':'m','perimeters':{'3->0':{'outline':o.tolist(),'boundaryEstimated':True,'maxDiscrepancyPx':4}}};assert forecast_fit([[.15,.15],[.85,.85]],[True,True],d,'0',c)['fits'];assert not forecast_fit([[.095,.4]],[True],d,'0',c)['fits'];assert not forecast_fit([[.101,.4]],[True],d,'0',c)['fits'];assert not forecast_fit([[.4,.4]],[False],d,'0',c)['fits'];assert not forecast_fit([[.4,.4]],[True],{**d,'receiptSha256':'stale'},'0',c)['fits'];print('Full FOV inside / measured edge margin / outside / invalid world / stale receipt PASS')

