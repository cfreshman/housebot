"""Current-only upright projections of native observed MediaPipe masks and joints."""
import argparse,collections,pathlib,sqlite3,time,json,sys
import numpy as np,cv2
try:
    from .camera_lens import uses_shared_projection,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv
except ImportError:
    from camera_lens import uses_shared_projection,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv

from person_hull_runtime import read,write,guard,stamp,iso,match_mask,SOURCES,decode_mask
from stereo_pose import bearing
from floor_tracking import project as floor_project,rig_targets,ground_anchor,measured_footprint
from track_filter import plausible
from partial_body_position import partial_position
def frame(root,src,db,now,g,observation_id=None):
 d=read(root/'person-masks'/f'{src}.json');c=read(root/'calibration'/f'{src}-registration.json');v=g.get(src,{})
 if not c or not v.get('validForWorldGeometry') or v.get('registrationGeneration')!=c.get('registeredAt'):return
 try:
  # Prefer the exact current mask receipt; independently use a current pose
  # observation if mask metadata is absent, expired, or not paired to this camera.
  row=None;mask_rows=[]
  if d and (observation_id is None or d.get('observationId')==observation_id) and -.5<=now-stamp(d.get('observedAt'))<=2 and d.get('validRegistration') and d.get('registrationGeneration')==c['registeredAt']:
   row=db.execute("select id,observed_at,payload from observations where id=? and source=? and kind='pose'",(d['observationId'],src)).fetchone()
   if row and row[1]==d['observedAt']:mask_rows=d.get('masks') or []
   else:row=None
  if row is None:
   if observation_id is not None:
    row=db.execute("select id,observed_at,payload from observations where id=? and source=? and kind='pose'",(observation_id,src)).fetchone()
   else:row=db.execute("select id,observed_at,payload from observations where source=? and kind='pose' order by observed_at desc,id desc limit 1",(src,)).fetchone()
  if not row or not -.5<=now-stamp(row[1])<=2:return
  p=json.loads(row[2]);rows=[]
  if p.get('camera_motion',{}).get('registrationGeneration')!=c['registeredAt']:return
  for i,pose in enumerate(p.get('poses',[])):
   ids=p.get('pose_track_ids',[])
   if i>=len(ids):continue
   m=next((m['mask'] for m in mask_rows if m['personIndex']==i and m['trackId']==ids[i]),None)
   rows.append(dict(mask=m,pose=pose,sensorTrackId=ids[i],world=(p.get('poses_world') or [])[i] if i<len(p.get('poses_world') or []) else []))
  return dict(id=row[0],stamp=stamp(row[1]),observedAt=row[1],camera=c,generation=c['registeredAt'],rows=rows)
 except (KeyError,ValueError,TypeError,sqlite3.Error,IndexError):return
def plane(camera,B,anchor,n,uv):
 C=np.asarray(camera['position_display']);R=np.asarray(camera['R_world_to_camera']);normal=C-anchor;normal-=n*(n@normal);length=np.linalg.norm(normal)
 if length<.1:return None
 normal/=length
 if uses_shared_projection(camera):
  xy,valid=pixel_to_tangent(uv,camera);ray=np.column_stack((xy,np.ones(len(xy))))@R@B;denom=ray@normal;valid&=abs(denom)>.05;depth=np.full(len(uv),np.nan);depth[valid]=((anchor-C)@normal)/denom[valid];out=C+depth[:,None]*ray;valid&=(depth>0)&np.isfinite(out).all(1);return [p.tolist() if good else None for p,good in zip(out,valid)]
 v=(np.asarray(uv)*[1920,1080]-[camera['cx'],camera['cy']])/camera['f'];v[:,0]*=1-camera.get('stretch',0)*np.minimum((v[:,0]*camera['f']/960)**2,1);r=np.linalg.norm(v,axis=1);theta=r.copy()
 for _ in range(10):theta-=(theta+camera['k']*theta**3-r)/(1+3*camera['k']*theta**2)
 xy=v*np.tan(theta)[:,None]/np.maximum(r,1e-8)[:,None];ray=np.column_stack((xy,np.ones(len(xy))))@R@B;denom=ray@normal
 valid=(theta>=0)&(theta<1.52)&(abs(theta+camera['k']*theta**3-r)<1e-5)&(abs(denom)>.05)
 depth=np.full(len(uv),np.nan);depth[valid]=((anchor-C)@normal)/denom[valid];out=C+depth[:,None]*ray
 valid&=(depth>0)&np.isfinite(out).all(1)
 return [p.tolist() if good else None for p,good in zip(out,valid)]
def layer(t,src,f,row,B,n):
 anchor=np.asarray(t['position']);cam=f['camera'];polygons=[]
 if row['mask']:
  mask=decode_mask(row['mask']).astype('uint8');h,w=mask.shape
  contours,hierarchy=cv2.findContours(mask,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
  if hierarchy is not None:
   def contour(c):
    p=cv2.approxPolyDP(c,.5,True).reshape(-1,2)
    if len(p)<3:return None
    q=plane(cam,B,anchor,n,(p+.5)/[w,h]);return q if q and all(x is not None for x in q) else None
   for i,c in enumerate(contours):
    if hierarchy[0,i,3]!=-1:continue
    outer=contour(c)
    if not outer:continue
    holes=[contour(contours[k]) for k in range(len(contours)) if hierarchy[0,k,3]==i]
    polygons.append(dict(outer=outer,holes=[x for x in holes if x]))
 joints=[None]*33;valid=[(i,p) for i,p in enumerate(row['pose'][:33]) if min(p.get('visibility') or 0,p.get('presence') or 0)>=.45 and 0<=p['x']<=1 and 0<=p['y']<=1]
 if valid:
  q=plane(cam,B,anchor,n,[[p['x'],p['y']] for _,p in valid])
  for (i,_),point in zip(valid,q or []):joints[i]=point
 if not polygons and not any(joints):return
 return dict(trackId=str(t['trackId']),source=src,observedAt=f['observedAt'],sourceObservationId=f['id'],registrationGeneration=f['generation'],anchor=anchor.tolist(),polygons=polygons,joints=joints,method='native 2D observation on upright calibrated camera-facing plane')
def local_anchor(root,room,f,row,B,n):
 # Same observed floor rays and learned partial body solver as floor tracker.
 # This is display-only single-view evidence, not a confirmed track or occupancy.
 pose=row['pose'];world=row['world'];cam=f['camera'];R=np.asarray(cam['R_world_to_camera']);C=np.asarray(cam['position_display'])
 if len(pose)!=33 or len(world)!=33:return None
 rig=rig_targets(world,R,B,f['observedAt']);ok,_=plausible(world,rig)
 if not ok:return None
 floor=room['room']['floor'];d=float(floor['plane']['offset'])
 learned=(read(root/'calibration/automatic-body-scale-experiment.json') or {}).get('results',[])
 scale=None
 if learned:
  q=learned[0]
  if q['scaleSamples']>=100 and abs(q['firstHalfScale']-q['secondHalfScale'])/q['scaleMedian']<.10:scale=float(q['scaleMedian'])
 footprint=measured_footprint(root,n,d)
 if footprint is not None:lo=footprint['polygon'].min(0);hi=footprint['polygon'].max(0)
 else:
  outlines=np.asarray([pt for poly in floor.get('outlines',[]) for pt in poly])
  if outlines.ndim!=2:return None
  lo=outlines[:,[0,2]].min(0);hi=outlines[:,[0,2]].max(0)
 return ground_anchor(pose,world,cam,B,R,C,n,d,scale,footprint,lo,hi)

def anchor_source_id(t,src,generation):
 rig=t.get('rigPose') or {};registrations=rig.get('sourceRegistration') or {}
 if registrations.get(src)!=generation:return None
 ids=rig.get('sourceObservationIds') or []
 if rig.get('space')=='room-absolute, two-view triangulated' and len(ids)==2:return ids[SOURCES.index(src)]
 if rig.get('space')=='room-absolute, single-view provisional depth' and t.get('source')==src:return t.get('observationId')
 return None

def exact_layer(t,src,f,B,n,generation):
 if not f or f.get('generation')!=generation or anchor_source_id(t,src,generation)!=f.get('id'):return None,None
 rows=f.get('rows') or []
 if len(rows)==1:row=rows[0]
 elif rows:row=match_mask((t.get('rigPose') or {}).get('joints') or {},f,B)
 else:row=None
 if not row:return None,None
 rec=layer(t,src,f,row,B,n)
 if rec:rec.update(anchorObservedAt=t['observedAt'],anchorSourceObservationIds=(t.get('rigPose') or {}).get('sourceObservationIds') or [t.get('observationId')],anchorMethod=(t.get('rigPose') or {}).get('space'),projectionState='exact-observed',sensorTrackId=row['sensorTrackId'])
 return rec,row['sensorTrackId']

def held_layer(previous,now,generation):
 if not previous or previous.get('registrationGeneration')!=generation or not -.5<=now-stamp(previous.get('observedAt'))<=2:return None
 return {**previous,'projectionState':'held-exact-observed'}

def main():
 p=argparse.ArgumentParser();p.add_argument('--state',type=pathlib.Path,required=True);p.add_argument('--output',type=pathlib.Path,required=True);p.add_argument('--seconds',type=float,default=0);a=p.parse_args();root=a.state;B=np.array(read(root/'calibration/reference-display-transform.json')['basis']);db=sqlite3.connect((root/'observations.sqlite').as_uri()+'?mode=ro',uri=True,timeout=.3)
 rings={s:collections.deque(maxlen=16) for s in SOURCES};coherent={};last=None;start=time.monotonic();counts=collections.Counter()
 while not a.seconds or time.monotonic()-start<a.seconds:
  now=time.time();g=guard(root,now)
  for s,r in rings.items():
   f=frame(root,s,db,now,g)
   if f and not any(x['id']==f['id'] for x in r):r.append(f)
   while r and now-r[0]['stamp']>2:r.popleft()
  room=read(root/'station-room.json') or {};out=[];floor=((room.get('room') or {}).get('floor') or {}).get('plane') or {};n=np.asarray(floor.get('normal',[]))
  if n.shape==(3,) and np.isfinite(n).all() and np.linalg.norm(n)>.1:
   n=n/np.linalg.norm(n);matched=set()
   for t in room.get('trackedPositions',[]):
    if not t.get('confirmed') or t.get('observationState')!='observed' or not -.5<=now-stamp(t.get('observedAt'))<=1.7:continue
    for s,r in rings.items():
     v=g.get(s,{})
     if not v.get('validForWorldGeometry'):continue
     generation=v.get('registrationGeneration');key=(str(t['trackId']),s);source_id=anchor_source_id(t,s,generation)
     if source_id is None:continue
     f=next((x for x in reversed(r) if x['id']==source_id and x['generation']==generation),None)
     if not f:f=frame(root,s,db,now,g,observation_id=source_id)
     rec,native=exact_layer(t,s,f,B,n,generation)
     if rec:coherent[key]=rec
     else:
      rec=held_layer(coherent.get(key),now,generation)
      native=rec.get('sensorTrackId') if rec else None
     if rec:
      out.append(rec);matched.add((s,native))
   # A held observation is original evidence, never reproject a newer pose onto it.
   coherent={k:v for k,v in coherent.items() if g.get(k[1],{}).get('validForWorldGeometry') and held_layer(v,now,g[k[1]].get('registrationGeneration'))}
   for s,r in rings.items():
    if not r or not g.get(s,{}).get('validForWorldGeometry'):continue
    f=r[-1]
    if now-f['stamp']>.75 or f['generation']!=g[s].get('registrationGeneration'):continue
    for row in f['rows']:
     native_id=row['sensorTrackId']
     if native_id is None or (s,native_id) in matched:continue
     try:anchor=local_anchor(root,room,f,row,B,n)
     except (KeyError,ValueError,TypeError,IndexError,np.linalg.LinAlgError):continue
     if not anchor:continue
     rec=layer(dict(trackId=f'source-local:{s}:{native_id}',position=anchor['position']),s,f,row,B,n)
     if rec:
      rec.update(sourceLocal=True,anchorMethod=anchor['method'],footLandmarks=anchor['footLandmarks'],rootProjectionError=anchor['rootProjectionError'],method='provisional independent camera-local measured pose projection; not fused occupancy')
      out.append(rec)
  key=tuple((x['trackId'],x['source'],x['sourceObservationId'],x.get('projectionState')) for x in out)
  if key!=last:
   if write(a.output,dict(schema=1,at=iso(now),layers=out)):
    last=key;counts.update(x['source'] for x in out)
  time.sleep(.10)
 print(json.dumps(dict(counts=counts)),flush=True)
if __name__=='__main__':main()
