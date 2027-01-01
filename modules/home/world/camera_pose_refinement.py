"""Candidate-only near-pose refinement. No acquisition, model, state writes, or scheduling.
Independent camera observations are required: fit on one receipt, gate on a distinct receipt.
Intrinsic calibration is frozen; original per-landmark held-out partition is preserved.
"""
import os
os.environ.setdefault("OMP_NUM_THREADS","1");os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import hashlib,json,math,re
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from camera_lens import pixel_to_tangent,camera_points_to_uv,pinhole
def sha(x):return hashlib.sha256(x).hexdigest()
def validate_input(e,source,regsha,mapsha,epoch):
 if e.get("source")!=source or e.get("registrationSha256")!=regsha or e.get("mapTransformSha256")!=mapsha or e.get("lensEpoch")!=epoch or not re.fullmatch("[a-f0-9]{64}",e.get("frameSha256","")):
  raise ValueError("observation receipt binding mismatch")
 ids=np.asarray(e["ids"],dtype=np.int64);X=np.asarray(e["xyz"],float);uv=np.asarray(e["uv"],float);held=np.asarray(e["held"],bool)
 if not (X.shape==(len(ids),3) and uv.shape==(len(ids),2) and held.shape==(len(ids),) and len(ids)==len(set(ids)) and np.isfinite(X).all() and np.isfinite(uv).all() and ((uv>=0)&(uv<=1)).all()):raise ValueError("invalid unique measured correspondences")
 return ids,X,uv,held
def from_quality(receipt,xyz_by_id,*,landmark_index_sha256,registration_sha256):
 """Adapt actual existing native solver receipt. Index digest checked by caller against exact archive."""
 q=receipt["quality"];assert q["landmarkIndexSha256"]==landmark_index_sha256
 assert receipt["priorRegistrationSha256"]==registration_sha256
 p=q["points"];ids=[int(x[0]) for x in p]
 return {"source":receipt["source"],"frameSha256":receipt["frameSha256"],"observedAt":receipt["frameObservedAt"],"registrationSha256":registration_sha256,"mapTransformSha256":q["mapTransformSha256"],"lensEpoch":receipt["lensEpoch"],"ids":ids,"xyz":[xyz_by_id[i] for i in ids],"uv":[x[1:3] for x in p],"held":[bool(x[3]) for x in p]}
def tangent(reg,uv):
 xy,valid=pixel_to_tangent(uv,reg)
 return xy,valid
def errors(reg,R,C,X,uv):
 q=(X-C)@R.T;positive=q[:,2]>1e-8
 if pinhole(reg):
  # Match existing fixed pinhole PnP quality contract: error scaled to native-equivalent 1280px width.
  pred,ok=camera_points_to_uv(q,reg);o=reg["opticalModel"]
  d=(pred-uv)*[1280,1280*o["height"]/o["width"]]
  return np.where(positive&ok,np.linalg.norm(d,axis=1),np.inf)
 xy,ok=tangent(reg,uv);d=(q[:,:2]/np.maximum(q[:,2,None],1e-8)-xy)*float(reg["f"])
 return np.where(positive&ok,np.linalg.norm(d,axis=1),np.inf)
def coverage(uv):
 return len(set(map(tuple,np.clip((uv*4).astype(int),0,3))))
def metrics(reg,R,C,X,uv,mask,threshold):
 e=errors(reg,R,C,X[mask],uv[mask]);u=uv[mask];ok=e<=threshold
 return {"total":int(mask.sum()),"inliers":int(ok.sum()),"coverageCells":coverage(u[ok]),"medianPx":float(np.median(e[ok])) if ok.any() else None,"p90Px":float(np.quantile(e[ok],.9)) if ok.any() else None,"allClippedRmsPx":float(np.sqrt(np.mean(np.minimum(e,threshold*2)**2))) if len(e) else None}
def refine(*,source,registration_bytes,transform_bytes,fit_evidence,heldout_evidence,rotation_limit_deg=2.,center_limit_fraction=.02,min_improvement_px=.10):
 reg=json.loads(registration_bytes);tr=json.loads(transform_bytes);rh=sha(registration_bytes);mh=sha(transform_bytes);epoch=reg.get("lensCalibration",{}).get("epoch")
 if reg.get("lensCalibration",{}).get("validated") is not True or not epoch:raise ValueError("unvalidated optical epoch")
 if reg.get("mapFrameSha256",mh)!=mh:raise ValueError("map frame mismatch")
 fi,X,u,h=validate_input(fit_evidence,source,rh,mh,epoch);ei,V,v,g=validate_input(heldout_evidence,source,rh,mh,epoch)
 if fit_evidence["frameSha256"]==heldout_evidence["frameSha256"]:raise ValueError("distinct independent evaluation frame required")
 roles={int(i):bool(x) for i,x in zip(fi,h)}
 # A landmark identity must refer to the identical immutable measured 3D point, not merely the same role.
 measured={int(i):point for i,point in zip(fi,X)}
 if any(int(i) in measured and not np.array_equal(measured[int(i)],point) for i,point in zip(ei,V)):raise ValueError("landmark geometry changed across receipts")
 if any(roles.get(int(i),bool(x))!=bool(x) for i,x in zip(ei,g)):raise ValueError("landmark split changed across frames")
 if set(fi[~h])&set(ei[g]):raise ValueError("heldout landmarks appear in fit")
 # One train-only small local solve; baseline and untouched evaluation heldout scored once each.
 R0=np.asarray(reg["R_world_to_camera"],float);t0=np.asarray(reg["t_world_to_camera"],float);C0=-R0.T@t0
 if not np.isfinite(R0).all() or not np.allclose(R0@R0.T,np.eye(3),atol=1e-4) or abs(np.linalg.det(R0)-1)>1e-4:raise ValueError("malformed existing rotation")
 fthreshold=8. if pinhole(reg) else 15.
 olderr=errors(reg,R0,C0,X,u);keep=(~h)&np.isfinite(olderr)&(olderr<=fthreshold)
 if keep.sum()<18 or g.sum()<6:return {"decision":"reject-insufficient-independent-landmarks","fitTrainUsable":int(keep.sum()),"evaluationHeldout":int(g.sum())}
 range0=float(np.median(np.linalg.norm(X[keep]-C0,axis=1)))
 if not range0>0:raise ValueError("degenerate training depth")
 translation_limit=range0*center_limit_fraction;rotlimit=np.radians(rotation_limit_deg)
 focal=float(reg["opticalModel"]["focalPx"]*1280/reg["opticalModel"]["width"]) if pinhole(reg) else float(reg["f"])
 xy,ok=tangent(reg,u[keep]);assert ok.all()
 def pose(z):
  R=Rotation.from_rotvec(z[:3]*rotlimit).as_matrix()@R0
  C=C0+z[3:]*translation_limit
  return R,C
 def residual(z):
  R,C=pose(z);q=(X[keep]-C)@R.T
  return ((q[:,:2]/np.maximum(q[:,2,None],1e-8)-xy)*focal).ravel()
 opt=least_squares(residual,np.zeros(6),bounds=(-np.ones(6),np.ones(6)),loss="soft_l1",f_scale=3,max_nfev=40)
 R,C=pose(opt.x);rot=float(np.linalg.norm(opt.x[:3])*rotation_limit_deg);move=float(np.linalg.norm(C-C0))
 oldtrain=metrics(reg,R0,C0,X,u,~h,fthreshold);newtrain=metrics(reg,R,C,X,u,~h,fthreshold)
 oldheld=metrics(reg,R0,C0,V,v,g,fthreshold);newheld=metrics(reg,R,C,V,v,g,fthreshold)
 gates={"bounded":rot<=rotation_limit_deg+1e-8 and move<=translation_limit+1e-8,"trainCommon":newtrain["inliers"]>=18 and newtrain["coverageCells"]>=4 and newtrain["medianPx"] is not None and newtrain["medianPx"]<6,
 "heldoutCommon":newheld["inliers"]>=6 and newheld["coverageCells"]>=3 and newheld["inliers"]/max(1,newheld["total"])>=.15 and newheld["medianPx"] is not None and newheld["medianPx"]<6 and newheld["p90Px"]<14,
 "noSupportLoss":newheld["inliers"]>=oldheld["inliers"] and newheld["coverageCells"]>=oldheld["coverageCells"],
 "heldoutImprovement":oldheld["medianPx"] is not None and newheld["medianPx"] is not None and oldheld["medianPx"]-newheld["medianPx"]>=min_improvement_px and newheld["p90Px"]<=oldheld["p90Px"] and newheld["allClippedRmsPx"]<oldheld["allClippedRmsPx"],
 "trainImprovement":newtrain["allClippedRmsPx"]<oldtrain["allClippedRmsPx"]}
 accepted=all(gates.values())
 return {"schema":1,"source":source,"registrationSha256":rh,"registrationGeneration":reg["registeredAt"],"mapTransformSha256":mh,"lensEpoch":epoch,"fitFrameSha256":fit_evidence["frameSha256"],"heldoutFrameSha256":heldout_evidence["frameSha256"],"decision":"candidate-improves-independent-heldout" if accepted else "reject-keep-existing-pose","worldGeometryEligible":False,"before":{"train":oldtrain,"heldout":oldheld},"after":{"train":newtrain,"heldout":newheld},"gates":gates,"translationLimitMapUnits":translation_limit,"translationChangeMapUnits":move,"rotationChangeDegrees":rot,"solverEvaluations":int(opt.nfev),"candidate":{"R_world_to_camera":R.tolist(),"t_world_to_camera":(-R@C).tolist(),"position_display":((C-np.asarray(tr["center"]))@np.asarray(tr["basis"])).tolist()}}

