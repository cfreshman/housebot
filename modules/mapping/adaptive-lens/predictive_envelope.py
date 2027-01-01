"""Grounded posture/motion envelope for delayed optical actuators.
Metric scale is unverified: velocities and feasible movement are body-length-relative.
"""
import math,numpy as np

def arr(x):
 try:a=np.asarray(x,float);return a if a.shape==(3,) and np.all(np.isfinite(a)) else None
 except (ValueError,TypeError):return None

def normalize(x):
 n=np.linalg.norm(x);return x/n if n>1e-8 else None

def floor_project(v,n):return v-n*np.dot(v,n)

def describe(joints,normal,points):
 n=normalize(np.asarray(normal,float));j={k:arr(v) for k,v in joints.items()};pel=j.get('pelvis');neck=j.get('neck');head=j.get('head');shape=np.asarray(points,float)
 torso=np.linalg.norm(neck-pel) if pel is not None and neck is not None else 0.;heights=[]
 # Actual skeletal chain length is less posture-sensitive than vertical silhouette span.
 for side in ('left','right'):
  hip=j.get(side+'_leg_0');knee=j.get(side+'_leg_1');ankle=j.get(side+'_leg_2')
  if hip is not None and knee is not None and ankle is not None and torso>0:
   heights.append(torso+np.linalg.norm(hip-knee)+np.linalg.norm(knee-ankle)+(np.linalg.norm(head-neck) if head is not None else torso*.32))
 scale=float(np.median(heights)) if heights else float(torso*2.8) if torso>0 else float(np.ptp(shape@n))
 if not np.isfinite(scale) or scale<.25:return {'posture':'unknown','bodyScale':None,'heading':None,'normal':n}
 posture='unknown';heading=None;vertical=None
 if torso>.05:
  vertical=abs(float((neck-pel)@n))/torso
  if vertical<.45:posture='reclining'
  elif vertical>.65:
   thigh=[];kneeAngles=[]
   for side in ('left','right'):
    h=j.get(side+'_leg_0');k=j.get(side+'_leg_1');a=j.get(side+'_leg_2')
    if h is not None and k is not None and np.linalg.norm(k-h)>.05:thigh.append(abs(float((k-h)@n))/np.linalg.norm(k-h))
    if h is not None and k is not None and a is not None:
     A=normalize(h-k);B=normalize(a-k)
     if A is not None and B is not None:kneeAngles.append(float(A@B))
   if thigh and min(thigh)<.45 and (not kneeAngles or max(kneeAngles)>-.6):posture='seated'
   elif thigh and min(thigh)>.65:posture='upright'
  # Facing from observed shoulder axis and head/nose horizontal displacement. Sign
  # is unknown without independent head direction, do not invent it from shoulder alone.
  L=j.get('left_0');R=j.get('right_0')
  if head is not None and L is not None and R is not None:
   nose=floor_project(head-neck,n);side=floor_project(R-L,n);front=normalize(np.cross(side,n))
   if front is not None and np.linalg.norm(nose)>.05*scale and abs(float(nose@front))>.025*scale:heading=front*np.sign(nose@front)
 pointing=None
 for side in ('left','right'):
  sh=j.get(side+'_0');el=j.get(side+'_1');wr=j.get(side+'_2')
  if sh is None or el is None or wr is None:continue
  ab=normalize(el-sh);bc=normalize(wr-el);arm=floor_project(wr-sh,n)
  if ab is not None and bc is not None and float(ab@bc)>.85 and np.linalg.norm(arm)>.18*scale:pointing=normalize(arm);break
 return {'pointing':pointing,'posture':posture,'bodyScale':scale,'bodyScaleBasis':'skeletal-chain' if heights else 'torso-relative' if torso>0 else 'silhouette-relative','heading':heading,'normal':n,'torsoVerticalCos':vertical}

def inside(x,z,poly):
 # Simple nonconvex polygon ray crossing on measured floor outline; uncertainty outside
 # measured geometry is not invented as unconstrained space.
 k=False
 for a,b in zip(poly,poly[1:]+poly[:1]):
  if (a[1]>z)!=(b[1]>z) and x<(b[0]-a[0])*(z-a[1])/(b[1]-a[1])+a[0]:k=not k
 return k

def clip_offset(root,delta,outline):
 if not outline:return delta
 poly=[(float(a[0]),float(a[2])) for a in outline if len(a)>=3]
 if len(poly)<3 or not inside(root[0],root[2],poly):return delta
 # Stop at first measured wall along feasible travel trajectory, not merely endpoint.
 last=0.
 for f in np.linspace(.04,1,25):
  p=root+delta*f
  if not inside(p[0],p[2],poly):break
  last=f
 return delta*last

def build(points,joints,root,normal,velocityXZ,covarianceXZ,horizon=8,outline=None,motion_hint=None):
 points=np.asarray(points,float);root=np.asarray(root,float);n=np.asarray(normal,float);n=n/np.linalg.norm(n);info=describe(joints,n,points);scale=info['bodyScale']
 if scale is None:return None,{'posture':'unknown','reason':'body scale unavailable'}
 vx,vz=np.asarray(velocityXZ,float);vy=-(n[0]*vx+n[2]*vz)/max(.3,n[1]);v=np.array([vx,vy,vz]);speed=float(np.linalg.norm(v));rate=speed/scale;heading=normalize(v) if rate>=.10 else info['heading'] if info['heading'] is not None else info.get('pointing');headingBasis='observed-world-velocity' if rate>=.10 else 'observed-facing' if info['heading'] is not None else 'observed-pointing' if info.get('pointing') is not None else 'unknown';P=np.asarray(covarianceXZ,float);eig,U=np.linalg.eigh(P);sigma=np.sqrt(np.maximum(eig,0));uncertainty=[]
 for k in (0,1):
  for sign in (-1,1):
   x,z=sign*1.5*sigma[k]*U[:,k];uncertainty.append(np.array([x,-(n[0]*x+n[2]*z)/max(.3,n[1]),z]))
 offsets=[np.zeros(3)];posture=info['posture'];stationary=bool(rate<.12 and posture in ('seated','reclining'))
 if stationary:
  # Limited ordinary posture shifts in the near future; actual observed movement still
  # included. No fictitious forced walking for a clearly resting person.
  radius=.16*scale
  for a in np.linspace(0,2*np.pi,8,endpoint=False):offsets.append(floor_project(np.array([math.cos(a),0,math.sin(a)])*radius,n))
  offsets.append(v*horizon)
 elif rate>=.10 and heading is not None:
  # Current world velocity gives movement heading; feasible speed in body lengths/s.
  # Do not cap measured faster motion; broaden for high/uncertain speeds.
  lateral=normalize(np.cross(n,heading));maxspeed=speed;minspeed=speed
  for t in (horizon*.25,horizon*.5,horizon):
   offsets.extend([v*t,heading*minspeed*t,heading*maxspeed*t])
   if lateral is not None:
    for a in (-.12,.12):offsets.append((math.cos(a)*heading+math.sin(a)*lateral)*speed*t)
 elif heading is not None:
  # Facing/pointing is a direction cue, not proof of intent. Standing still has a
  # smaller forward feasible onset and local lateral/back uncertainty, not a full
  # walking circle. Actual velocity takes precedence when movement begins.
  lateral=normalize(np.cross(n,heading));forward=speed*horizon
  offsets.extend([v*horizon,heading*forward,heading*forward*.5,-heading*.10*scale])
  if lateral is not None:offsets.extend([heading*forward+lateral*.10*scale,heading*forward-lateral*.10*scale,lateral*.12*scale,-lateral*.12*scale])
 else:
  # No evidence of facing/pointing/travel: do not invent a full-speed walk in every
  # direction. Retain local body-relative uncertainty, actual velocity and covariance;
  # approaches to any edge remain wider due the fit margin.
  radius=.32*scale
  for a in np.linspace(0,2*np.pi,8,endpoint=False):offsets.append(floor_project(np.array([math.cos(a),0,math.sin(a)])*radius,n))
  offsets.append(v*horizon)
 travel=[clip_offset(root,o,outline) for o in offsets];expanded=travel+[clip_offset(root,o+u,outline) for o in travel for u in uncertainty]
 envelope=np.concatenate([points+d for d in expanded],axis=0);return envelope,{'posture':posture,'bodyScale':scale,'bodyScaleBasis':info.get('bodyScaleBasis'),'speedBodyLengthsPerSecond':rate,'heading':heading.tolist() if heading is not None else None,'headingBasis':headingBasis,'horizonSeconds':horizon,'stationaryResting':stationary,'maxGroundTravelBodyLengths':float(max(np.linalg.norm(x) for x in travel)/scale),'metricScaleVerified':False,'rootEnvelope':[(root+x).tolist() for x in expanded]}

if __name__=='__main__':
 points=np.array([[.45,0,.45],[.55,0,.45],[.45,1,.55],[.55,1,.55]]);root=[.5,0,.5];n=[0,1,0];P=[[.0001,0],[0,.0001]]
 sitting={'pelvis':[.5,.5,.5],'neck':[.5,.9,.5],'head':[.5,1,.54],'left_leg_0':[.46,.5,.5],'left_leg_1':[.46,.5,.7],'left_leg_2':[.46,.1,.7]}
 recline={'pelvis':[.5,.3,.5],'neck':[.8,.3,.5],'head':[.9,.3,.5]}
 upright={'pelvis':[.5,.5,.5],'neck':[.5,.9,.5],'head':[.5,1,.52],'left_leg_0':[.46,.5,.5],'left_leg_1':[.46,.25,.5],'left_leg_2':[.46,0,.5]}
 a,x=build(points,sitting,root,n,[0,0],P,8);assert x['posture']=='seated' and x['stationaryResting']
 b,y=build(points,recline,root,n,[0,0],P,8);assert y['posture']=='reclining' and y['stationaryResting']
 c,z=build(points,upright,root,n,[.15,0],P,8);assert z['posture']=='upright' and not z['stationaryResting'] and c[:,0].max()>a[:,0].max()+.5
 d,u=build(points,upright,root,n,[0,0],P,8);assert u['maxGroundTravelBodyLengths']<2.0
 wall=[[0,0,0],[1,0,0],[1,0,1],[0,0,1]];e,w=build(points,upright,root,n,[.15,0],P,8,wall);assert w['maxGroundTravelBodyLengths']<z['maxGroundTravelBodyLengths']
 # Same projected crop: seated fit while forward walking necessarily approaches edge.
 assert a[:,0].max()<.85 and c[:,0].max()>.85
 print('posture resting/upright, body-relative speed, unknown heading, delayed boundary and measured wall constraints PASS')





