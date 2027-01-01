"""Verified optical-mode geometry. Alternate pixels map to a fixed broad anchor lens.
No implicit extrapolation, no replacement of the measured mount or legacy broad calibration.
"""
import math
import numpy as np
TERMS=('1','x','y','x2','xy','y2','x3','x2y','xy2','y3')
DIM=np.array([1920.,1080.])
def alternate(cam):return isinstance(cam.get('lensModel'),dict)
def pinhole(cam):return isinstance(cam.get("opticalModel"),dict) and cam["opticalModel"].get("kind")=="pinhole-radial-v1"
def uses_shared_projection(cam):return alternate(cam) or pinhole(cam)
def pinhole_params(cam):
 m=cam["opticalModel"];f,cx,cy,w,h,k=[float(m[x]) for x in ("focalPx","cx","cy","width","height","radialK1")]
 if not np.isfinite([f,cx,cy,w,h,k]).all() or f<=0 or min(w,h)<=0:raise ValueError("invalid pinhole intrinsics")
 return f,np.array([cx,cy]),np.array([w,h]),k
def pinhole_to_tangent(uv,cam):
 f,c,dim,k=pinhole_params(cam);uv=np.asarray(uv,float).reshape(-1,2);v=(uv*dim-c)/f
 r=np.linalg.norm(v,axis=1);rho=r.copy();valid=np.isfinite(v).all(1)&((uv>=0)&(uv<=1)).all(1)
 for _ in range(20):
  derivative=1+3*k*rho*rho;ok=np.abs(derivative)>1e-8;valid&=ok
  rho-=np.where(ok,(rho+k*rho**3-r)/np.where(ok,derivative,1),0)
 valid&=(rho>=0)&(1+3*k*rho*rho>0)&(np.abs(rho+k*rho**3-r)<1e-6)
 xy=v*np.divide(rho,r,out=np.ones_like(r),where=r>1e-10)[:,None]
 return np.where(valid[:,None],xy,0),valid
def pinhole_camera_to_uv(q,cam):
 f,c,dim,k=pinhole_params(cam);q=np.asarray(q,float).reshape(-1,3);z=q[:,2];valid=np.isfinite(q).all(1)&(z>.06)
 xy=q[:,:2]/np.maximum(z,1e-8)[:,None];r2=np.sum(xy*xy,axis=1);uv=(xy*(1+k*r2)[:,None]*f+c)/dim
 valid&=(1+3*k*r2>0)&np.isfinite(uv).all(1)&((uv>=0)&(uv<=1)).all(1)
 return np.where(valid[:,None],uv,0),valid
def valid_model(model):
 if not isinstance(model,dict) or model.get('kind')!='anchor-polynomial-v1' or model.get('validated') is not True:return False
 try:
  for k in ('altToAnchor','anchorToAlt'):
   q=model[k];a=np.asarray(q['coefficients'],float)
   if a.shape not in ((10,2),(2,10)) or not np.isfinite(a).all() or tuple(q['terms'])!=TERMS:return False
  for k in ('validAltBounds','validAnchorBounds'):
   b=np.asarray(model[k],float)
   if b.shape!=(4,) or not np.isfinite(b).all() or not np.all((b>=0)&(b<=1)) or not np.all(b[2:]>b[:2]):return False
  return model.get('coordinateConvention','').startswith('centered-normalized')
 except (KeyError,ValueError,TypeError):return False

def poly(uv,spec):
 uv=np.asarray(uv,float);q=uv*2-1;x,y=q[:,0],q[:,1];A=np.column_stack([np.ones(len(q)),x,y,x*x,x*y,y*y,x*x*x,x*x*y,x*y*y,y*y*y]);c=np.asarray(spec['coefficients'],float);c=c.T if c.shape==(2,10) else c;return (A@c+1)*.5

def inside(uv,bounds,hull=None):
 q=np.asarray(uv,float);b=np.asarray(bounds,float);ok=np.isfinite(q).all(1)&((q>=b[:2]-1e-7)&(q<=b[2:]+1e-7)).all(1)
 if hull is not None:
  p=np.asarray(hull,float)
  if p.ndim==2 and p.shape[1]==2 and len(p)>=3:
   # Convex observed correspondence hull; require inside all oriented edges.
   edge=np.roll(p,-1,axis=0)-p;dist=(q[:,None,0]-p[None,:,0])*edge[None,:,1]-(q[:,None,1]-p[None,:,1])*edge[None,:,0];ok&=(np.all(dist>=-1e-6,axis=1)|np.all(dist<=1e-6,axis=1))
 return ok

def warp(uv,cam,direction):
 q=np.asarray(uv,float).reshape(-1,2);m=cam.get('lensModel');valid=np.isfinite(q).all(1)&((q>=0)&(q<=1)).all(1)
 if not alternate(cam):return q,valid
 if not valid_model(m):return np.zeros_like(q),np.zeros(len(q),bool)
 a=direction=='altToAnchor';src='Alt' if a else 'Anchor';dst='Anchor' if a else 'Alt';reverse='anchorToAlt' if a else 'altToAnchor'
 valid&=inside(q,m['valid'+src+'Bounds'],m.get('valid'+src+'Hull'));p=poly(q,m[direction]);valid&=inside(p,m['valid'+dst+'Bounds'],m.get('valid'+dst+'Hull'))
 # Reject uncertain/inconsistent inverse, with a bounded native-pixel tolerance. Measured support, not an extrapolated ray.
 returned=poly(p,m[reverse]);err=np.linalg.norm((returned-q)*DIM,axis=1);p90=m.get('roundtripP90Px',5.)
 try:tol=max(4.,min(12.,2*float(p90)))
 except (ValueError,TypeError):tol=4.
 valid&=err<=tol
 return np.where(valid[:,None],p,0.),valid

def anchor_domain(q,cam):
 # On nonmonotone SuperView side branch, an observed ray is ambiguous. Alternate activation
 # only admits the invertible central branch. Broad legacy paths remain unchanged.
 u=(q[:,0]*1920-cam['cx'])/960;s=float(cam.get('stretch',0));limit=min(1.,math.sqrt(1/(3*s))) if s>0 else 1.
 return np.abs(u)<limit-1e-5

def pixel_to_tangent(uv,cam):
 if pinhole(cam):return pinhole_to_tangent(uv,cam)
 a,valid=warp(uv,cam,'altToAnchor');v=(a*DIM-[cam['cx'],cam['cy']])/cam['f'];v[:,0]*=1-cam.get('stretch',0)*np.minimum((v[:,0]*cam['f']/960)**2,1);r=np.linalg.norm(v,axis=1);theta=r.copy()
 if alternate(cam):valid&=anchor_domain(a,cam)
 for _ in range(10):
  derivative=1+3*cam['k']*theta**2;ok=abs(derivative)>1e-8;valid&=ok;theta-=np.where(ok,(theta+cam['k']*theta**3-r)/np.where(ok,derivative,1.),0.)
 valid&=np.isfinite(theta)&(theta>=0)&(theta<1.52)&(np.abs(theta+cam['k']*theta**3-r)<1e-5);xy=v*np.tan(np.clip(theta,0,1.52))[:,None]/np.maximum(r,1e-9)[:,None]
 return np.where(valid[:,None],xy,0.),valid

def camera_points_to_uv(q,cam):
 if pinhole(cam):return pinhole_camera_to_uv(q,cam)
 q=np.asarray(q,float).reshape(-1,3);valid=np.isfinite(q).all(1)&(q[:,2]>.06);z=np.maximum(q[:,2],1e-8);t=q[:,:2]/z[:,None];r=np.linalg.norm(t,axis=1);theta=np.arctan(r);rad=theta+cam['k']*theta**3;pix=t*(rad/np.maximum(r,1e-9))[:,None]*cam['f'];s=float(cam.get('stretch',0));target=np.abs(pix[:,0]/960)
 high=min(1.,math.sqrt(1/(3*s))) if s>0 else 1.;hi=np.full(len(q),high);lo=np.zeros(len(q));valid&=target<=high*(1-s*high*high)+1e-8
 if s>0:
  for _ in range(26):
   m=(lo+hi)*.5;k=m*(1-s*m*m)<target;lo=np.where(k,m,lo);hi=np.where(k,hi,m)
  raw=np.sign(pix[:,0])*(lo+hi)*.5*960
 else:raw=pix[:,0]
 a=np.column_stack([(raw+cam['cx'])/1920,(pix[:,1]+cam['cy'])/1080]);valid&=np.isfinite(a).all(1)&((a>=0)&(a<=1)).all(1)
 if alternate(cam):valid&=anchor_domain(a,cam)
 out,inside_mode=warp(a,cam,'anchorToAlt');valid&=inside_mode
 return np.where(valid[:,None],out,0.),valid

def ray_one(uv,cam):
 xy,ok=pixel_to_tangent([uv],cam)
 if not ok[0]:return None
 q=np.r_[xy[0],1.];return q/np.linalg.norm(q)

def pixel_one(q,cam):
 uv,ok=camera_points_to_uv([q],cam);return uv[0] if ok[0] else None

def project_display(P,cam,B):
 q=(np.asarray(P,float).reshape(-1,3)-np.asarray(cam['position_display']))@np.asarray(B).T@np.asarray(cam['R_world_to_camera']).T
 return camera_points_to_uv(q,cam)

def cached_registration(cache,requested):
 entry=cache['entries'][str(requested)]
 if entry.get('validated') is not True:raise ValueError('lens mode not validated')
 q=dict(cache['anchorLegacy'])
 if entry.get('lensModel') is not None:q['lensModel']=entry['lensModel']
 else:q.pop('lensModel',None)
 return q
