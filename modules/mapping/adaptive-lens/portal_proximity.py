"""Verified measured portal approach from predicted grounded body roots."""
import numpy as np

def point_segment(p,a,b):
 v=b-a;d=float(v@v);k=float(np.clip((p-a)@v/max(d,1e-9),0,1));return float(np.linalg.norm(p-a-k*v))
def approaching(root_path,body_scale,portals):
 if not root_path or body_scale is None:return []
 pts=np.asarray(root_path,float)[:,[0,2]];root=pts[0];radius=.22*float(body_scale);out=[]
 for portal in portals:
  seg=portal.get('floorSegmentXZ');sides=portal.get('zoneSides',[])
  if portal.get('status')!='verified-observed' or not portal.get('crossingEligible') or None not in sides or not isinstance(seg,list) or len(seg)!=2:continue
  a,b=np.asarray(seg,float)
  if a.shape!=(2,) or b.shape!=(2,):continue
  # Evaluate trajectory from current root to every feasible predicted root; capture
  # crossings even if endpoint already passed the portal. Bound by body scale.
  dist=min(point_segment(root+(p-root)*t,a,b) for p in pts for t in np.linspace(0,1,16))
  if dist<=radius:out.append({'portalId':portal.get('id'),'minimumDistanceBodyLengths':round(dist/body_scale,3),'corners':portal.get('corners',[])})
 return out
def native_pose_bounds(pose):
 points=[]
 for l in pose:
  if isinstance(l,dict):x=l.get('x');y=l.get('y');conf=min(l.get('visibility',0),l.get('presence',0))
  elif isinstance(l,(list,tuple)) and len(l)>=3:x,y,conf=l[:3]
  else:continue
  if isinstance(x,(int,float)) and isinstance(y,(int,float)) and isinstance(conf,(int,float)) and conf>=.5 and 0<=x<=1 and 0<=y<=1:points.append((x,y))
 if len(points)<5:return None
 a=np.asarray(points);lo=a.min(0);hi=a.max(0);return (float(lo[0]),float(lo[1]),float(hi[0]),float(hi[1]))
def portal_roi(uv,valid):
 a=np.asarray(uv)[np.asarray(valid,bool)]
 if len(a)<2:return None
 lo=a.min(0);hi=a.max(0);size=hi-lo;pad=np.maximum([.035,.035],size*[.25,.18]);return tuple(np.r_[np.maximum(0,lo-pad),np.minimum(1,hi+pad)])
def overlaps(a,b):return a is not None and b is not None and min(a[2],b[2])>=max(a[0],b[0]) and min(a[3],b[3])>=max(a[1],b[1])
if __name__=='__main__':
 door={'id':'door','status':'verified-observed','crossingEligible':True,'zoneSides':[None,'inside'],'floorSegmentXZ':[[1,0],[1,1]],'corners':[[1,0,0],[1,0,1],[1,2,1],[1,2,0]]}
 assert approaching([[.5,0,.5],[1.5,0,.5]],1,[door])[0]['portalId']=='door';assert not approaching([[.1,0,.1],[.2,0,.1]],1,[door]);assert not approaching([[.5,0,.5],[1.5,0,.5]],1,[{**door,'status':'provisional'}]);print('verified directional portal approach/crossing/resting far fixture PASS')

