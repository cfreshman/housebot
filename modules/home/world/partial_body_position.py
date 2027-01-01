"""General partial-body localization using automatically learned cross-view body-to-room scale."""
import numpy as np
from scipy.optimize import least_squares
from track_filter import ray

def partial_position(pose,world,cam,B,R,C,n,d,scale):
    if len(world)!=33 or len(pose)!=33 or not np.isfinite(scale):return None
    coords=np.array([[l['x'],l['y'],l['z']] for l in world],float)*scale; A=[];b=[];obs=[];J=[]
    for j in (0,7,8,9,10,11,12,13,14,15,16,23,24,25,26,27,28):
        if min(world[j].get('visibility') or 0,world[j].get('presence') or 0)<.55:continue
        q=ray(pose[j],cam,B,R)
        if q is None:continue
        u=q@B.T@R.T
        if u[2]<=0.05:continue
        ux,uy=u[:2]/u[2];x,y,z=coords[j];A.extend([[1,0,-ux],[0,1,-uy]]);b.extend([ux*z-x,uy*z-y]);obs.append([ux,uy]);J.append(j)
    if len(J)<6:return None
    A=np.array(A);b=np.array(b);t0=np.linalg.lstsq(A,b,rcond=None)[0]
    if t0[2]<.2 or t0[2]>30:return None
    obs=np.array(obs);p=coords[J]
    def err(t):
        q=p+t;return ((q[:,:2]/np.maximum(q[:,2,None],.03)-obs)*cam['f']).ravel()
    fit=least_squares(err,t0,loss='soft_l1',f_scale=5,max_nfev=35,bounds=([-20,-20,.2],[20,20,30]));r=np.linalg.norm(err(fit.x).reshape(-1,2),axis=1)
    if np.median(r)>13 or np.percentile(r,90)>32:return None
    pelvis=(coords[23]+coords[24])*.5+fit.x;root=(pelvis@R)@B+C;height=float(n@root+d)
    if not .25<height<3.3:return None
    ground=root-height*n
    return {'position':ground.tolist(),'rootHeight':height,'jointCount':len(J),'medianRayProjectionPx':float(np.median(r)),'bodyToRoomScale':float(scale),'quality':'provisional root from observed partial body and learned cross-view scale'}
