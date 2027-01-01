"""Geometric bridge for joint multi-view pose; no production I/O or inference."""
from dataclasses import dataclass
from datetime import datetime,timezone
import hashlib, json
import numpy as np
import cv2
from camera_lens import camera_points_to_uv,pixel_to_tangent,project_display

@dataclass(frozen=True)
class RoomFrame:
    display_to_model: np.ndarray # orthonormal rows: X,Y,Z; model Z up
    origin_display: np.ndarray
    display_units_per_metre: float
    def points_to_mm(self,p):return (np.asarray(p)-self.origin_display)@self.display_to_model.T*(1000/self.display_units_per_metre)
    def points_to_display(self,p):return np.asarray(p)@self.display_to_model*(self.display_units_per_metre/1000)+self.origin_display

def room_frame(normal,offset,body_scale):
    s=float(body_scale['scaleMedian']); samples=int(body_scale['scaleSamples']);a=float(body_scale['firstHalfScale']);b=float(body_scale['secondHalfScale'])
    if not np.isfinite([s,a,b]).all() or s<=0 or samples<100 or abs(a-b)/s>=.10:raise ValueError('metric room scale not established')
    z=np.asarray(normal,float);norm=np.linalg.norm(z)
    if not np.isfinite(z).all() or norm<1e-6:raise ValueError('floor plane not established')
    z/=norm;o=-float(offset)/norm*z
    if z[1]<0:z=-z
    # Select an orthogonal metric frame, not a hardcoded layout. Display Y is up.
    x=np.array([1.,0.,0.]);x-=np.dot(x,z)*z
    if np.linalg.norm(x)<.1:x=np.array([0.,0.,1.]);x-=np.dot(x,z)*z
    x/=np.linalg.norm(x);y=np.cross(z,x)
    return RoomFrame(np.stack([x,y,z]),o,s)

def rectifier(cam,basis,room,width=960,height=512):
    # Choose square-pixel virtual pinhole with an evidence-defined useful FOV. No extrapolation.
    xs=np.linspace(0,1,65);ys=np.linspace(0,1,37);u,v=np.meshgrid(xs,ys);t,valid=pixel_to_tangent(np.column_stack([u.ravel(),v.ravel()]),cam)
    if valid.sum()<100:raise ValueError('insufficient calibrated native optical coverage')
    # Quantile prevents near-horizon samples wasting almost all of the output pixels.
    extent=np.maximum(np.quantile(np.abs(t[valid]),.94,axis=0),.05)
    cx=(width-1)/2;cy=(height-1)/2;f=float(min(cx/extent[0],cy/extent[1]));
    X,Y=np.meshgrid(np.arange(width),np.arange(height));q=np.stack([(X-cx)/f,(Y-cy)/f,np.ones_like(X)],axis=-1).reshape(-1,3)
    uv,known=camera_points_to_uv(q,cam);uv=uv.reshape(height,width,2);known=known.reshape(height,width)
    R=np.asarray(cam['R_world_to_camera'])@np.asarray(basis)@room.display_to_model.T;T=room.points_to_mm(cam['position_display'])
    if not np.allclose(R@R.T,np.eye(3),atol=.01) or np.linalg.det(R)<.99:raise ValueError('invalid camera orientation')
    model_camera={'R':R.tolist(),'T':T.reshape(3,1).tolist(),'fx':f,'fy':f,'cx':cx,'cy':cy,'k':[[0.],[0.],[0.]],'p':[[0.],[0.]]}
    return model_camera,uv,known

def rectify(rgb,uv,valid):
    rgb=np.asarray(rgb);h,w=rgb.shape[:2]
    map_x=np.where(valid,uv[:,:,0]*w,-1).astype(np.float32);map_y=np.where(valid,uv[:,:,1]*h,-1).astype(np.float32)
    return cv2.remap(rgb,map_x,map_y,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=(0,0,0))

def camera_configuration_key(items,room):
    # Official model caches projected grids by sequence name. Include full selection + generation + calibration/pinhole.
    fields=[{'source':s['source'],'registrationGeneration':s['registrationGeneration'],'camera':s['modelCamera']} for s in items]
    fields.append({'roomFrame':room.display_to_model.tolist(),'origin':room.origin_display.tolist(),'scale':room.display_units_per_metre})
    return hashlib.sha256(json.dumps(fields,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def select_bundle(candidates,target_utc,max_skew_s=.050):
    # Absolute optical timestamp only; caller must resolve clock uncertainty using existing timing authority.
    target=float(target_utc); selected=[];seen=set()
    for c in sorted(candidates,key=lambda c:abs(float(c['exposureUtc'])-target)):
        if c['source'] in seen or not c.get('calibratedCurrent') or not c.get('clockBounded'):continue
        if not c.get('frameSha256') or not c.get('captureEpoch') or not c.get('registrationGeneration'):continue
        unc=float(c['exposureUncertaintySeconds']);clock=float(c['exposureUtc'])
        if not np.isfinite([clock,unc]).all() or unc<0:continue
        skew=abs(clock-target)+unc
        if skew>max_skew_s:continue
        if any(abs(clock-float(a['exposureUtc']))+unc+float(a['exposureUncertaintySeconds'])>max_skew_s for a in selected):continue
        selected.append(c);seen.add(c['source'])
    return sorted(selected,key=lambda c:c['source'])

def project_result(joints_mm,all_current_cameras,basis,room,source_receipts):
    if len(source_receipts)<2:raise ValueError('monocular input cannot establish measured depth')
    X=room.points_to_display(joints_mm); projections={}
    for src,cam in all_current_cameras.items():
        uv,valid=project_display(X,cam,basis);projections[src]={'normalizedUV':uv.tolist(),'valid':valid.tolist()}
    return {'jointsDisplay':X.tolist(),'sourceReceipts':source_receipts,'nativeProjections':projections,'space':'room display; joint neural multiview prediction; not ground truth'}

