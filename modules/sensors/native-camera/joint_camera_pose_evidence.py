"""Read-only acoustic/visual pose evidence contract; no hardware names or guessed coordinates.
All physical constraints must refer to independently verified building-frame anchor receipts
and calibrated common monotonic clock intervals. Unknown latency is NOT physical range.
"""
from dataclasses import dataclass
import math,json
import numpy as np
@dataclass(frozen=True)
class Anchor:
 identity:str
 xyz:tuple
 uncertainty_m:float
 geometry_receipt:str
 building_frame:str
@dataclass(frozen=True)
class Arrival:
 observation_id:str
 stimulus_id:str
 receiver_id:str
 source_id:str
 common_clock_epoch:str|None
 clock_uncertainty_ms:float|None
 direct_path_candidate:bool
 # signed estimate of propagation time, *after* independently calibrated electronics latency
 propagation_ms:float|None
 electronics_uncertainty_ms:float|None
 provenance_receipts:tuple
@dataclass(frozen=True)
class Rig:
 sensor_id:str
 anchor_id:str
 # physical transform in camera coordinates not an inferred host-name match
 offset_camera_xyz:tuple
 uncertainty_m:float
 association_receipt:str
def triangle_sanity(distance,m1,m2):
 return abs(distance)<=float(np.linalg.norm(np.asarray(m1)-np.asarray(m2)))+1e-9
def anchor_xyz(a,frame):
 if a.building_frame!=frame or not a.geometry_receipt or a.uncertainty_m<0:raise ValueError("unverified anchor/frame")
 p=np.array(a.xyz,float)
 if p.shape!=(3,) or not np.isfinite(p).all():raise ValueError("invalid anchor")
 return p
def path_interval(a:Arrival,c=343.0):
 # No calibrated common epoch or electronics delay: event coincidence may inform timing
 # research but not physical distance.
 if not a.direct_path_candidate or not a.common_clock_epoch or not a.provenance_receipts or a.propagation_ms is None or a.clock_uncertainty_ms is None or a.electronics_uncertainty_ms is None:return None
 if min(a.clock_uncertainty_ms,a.electronics_uncertainty_ms)<0:return None
 # conservative sum of timing interval bounds, not independent gaussian assumptions
 t=a.propagation_ms*c/1000;u=(a.clock_uncertainty_ms+a.electronics_uncertainty_ms)*c/1000
 if t+u<0:return None
 return (max(0,t-u),max(0,t+u))
def position_constraints(candidate,rig,arrivals,anchors,building_frame,camera_to_world=None):
 p=np.asarray(candidate,float);rot=np.eye(3) if camera_to_world is None else np.asarray(camera_to_world,float)
 if not rig.association_receipt or rig.uncertainty_m<0: return {"geometricConstraints":0,"reason":"missing verified physical rig association"}
 xyz=p+rot@np.asarray(rig.offset_camera_xyz,float)
 accepted=[];skipped=[];jac=[]
 for a in arrivals:
  if a.receiver_id!=rig.sensor_id:continue
  anchor=anchors.get(a.source_id);interval=path_interval(a)
  if anchor is None or interval is None:
   skipped.append(a.observation_id);continue
  q=anchor_xyz(anchor,building_frame);d=float(np.linalg.norm(xyz-q))
  lo=max(0,interval[0]-rig.uncertainty_m-anchor.uncertainty_m);hi=interval[1]+rig.uncertainty_m+anchor.uncertainty_m
  residual=max(0,lo-d,d-hi)
  accepted.append({"observation":a.observation_id,"distanceHypothesis":d,"observedInterval":[lo,hi],"residualOutsideIntervalM":residual})
  if d>1e-9:jac.append((xyz-q)/d)
 # Rank 3 necessary for local positional observability, not globally unique or enough to select orientation.
 rank=int(np.linalg.matrix_rank(np.array(jac))) if jac else 0
 return {"geometricConstraints":len(accepted),"localPositionJacobianRank":rank,"rank3NecessaryButNotSufficient":True,"rangeResiduals":accepted,"unusableForDistance":skipped,"score":sum(a["residualOutsideIntervalM"]**2 for a in accepted),"absolutePoseEstablished":False}
if __name__=="__main__":
 # Synthetic-only sanity: unaligned event cannot produce a range or fake pose.
 a=Arrival("example","same-event","mic","speaker",None,None,True,4,None,("raw-pcm",))
 assert path_interval(a) is None
 # Calibrated 4ms propagation ±1.5ms yields conservative interval.
 b=Arrival("example2","known","mic","speaker","clock-epoch",.5,True,4,1,("actual-render","mic-native","clock-fit"))
 lo,hi=path_interval(b);assert abs(lo-.8575)<.001 and abs(hi-1.8865)<.001
 print("PASS: unknown clock produces no range; calibrated uncertainty retained; no pose promotion")
