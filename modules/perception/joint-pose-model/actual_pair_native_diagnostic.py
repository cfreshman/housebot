"""Finite diagnostic: real archived pair, unchanged official weights/threshold; no live state."""
import json, pathlib, sys, hashlib, time, os
root=pathlib.Path(__file__).resolve().parent
sys.path[:0]=[str(root/"actual-pair"),str(root/"official/lib"),str(root/"deps")]
import numpy as np, cv2, torch
from core.config import config, update_config
from models import resnet, faster_voxelpose
from joint_pose_geometry import room_frame, rectifier, rectify
from camera_lens import pixel_to_tangent, camera_points_to_uv,project_display
torch.set_num_threads(1); torch.set_num_interop_threads(1); cv2.setNumThreads(1)
assert torch.cuda.is_available()
gpu=torch.cuda.mem_get_info()
assert gpu[0]>1800*1024**2, "Insufficient GPU headroom"
d=root/"actual-pair"; manifest=json.loads((d/"manifest.json").read_text()); floor=manifest["floor"]; room=room_frame(floor["normal"],floor["offset"],manifest["scale"])
basis=np.asarray(manifest["frames"][0]["historicalCalibration"]["mapBasis"])
footprint=room.points_to_mm(np.concatenate([np.asarray(x)for x in floor["outlines"]])); lo,hi=footprint.min(0),footprint.max(0)
update_config(str(root/"official/demo/config.yaml")); config.DEVICE="cuda:0"; config.DATASET.ORI_IMAGE_SIZE=[960,512]; config.DATASET.IMAGE_SIZE=[960,512]
config.CAPTURE_SPEC.SPACE_CENTER=[float((lo[0]+hi[0])*.5),float((lo[1]+hi[1])*.5),1000.]
assert config.CAPTURE_SPEC.MIN_SCORE==.3
for name,digest in [("backbone.pth","709b82590f66aa2f806c3db433e263e8122ff44b76e82f7604f82e49ed739a75"),("panoptic.pth","13f342d9093b535337cafddbf82b2a7aa55332b53651582a4e5176c3551eaa46")]:
 assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest
b=resnet.get(config).eval(); m=faster_voxelpose.get(config).eval()
b.load_state_dict(torch.load(root/"backbone.pth",weights_only=True,map_location="cpu"),strict=True)
m.load_state_dict(torch.load(root/"panoptic.pth",weights_only=True,map_location="cpu"),strict=True)
b=b.cuda();m=m.cuda()
# Map actual comparator to Panoptic semantics; hips/shoulders midpoint used only for diagnostic ROI.
ids=[[11,12],[0],[23,24],[11],[13],[15],[23],[25],[27],[12],[14],[16],[24],[26],[28]]
data=[]; nativeReceipt=json.loads((root/"native-exact-pair"/"receipt.json").read_text())
for f in manifest["frames"]:
 hc=f["historicalCalibration"]; cam=hc["registration"]; raw=(d/f"{f['source']}.jpg").read_bytes()
 assert hashlib.sha256(raw).hexdigest()==f["sha256"] and f["worldGeometryEligible"] and hc["alignment"]["status"]=="stable" and hc["mapTransformSha256"]==floor["mapTransformSha256"] and hc["authorityObservedAt"]==f["observedAt"] and np.allclose(basis,hc["mapBasis"])
 nativeBlob=(root/"native-exact-pair"/f"{f['source']}.png").read_bytes(); rr=next(r for r in nativeReceipt["samples"] if r["source"]==f["source"]); assert rr["nativeSha256"]==hashlib.sha256(nativeBlob).hexdigest() and rr["pts"]==f["captureClock"]["sourcePts"] and rr["archivedJpegSha256"]==f["sha256"] and rr["downsamplePSNR"]>26
 native=cv2.cvtColor(cv2.imdecode(np.frombuffer(nativeBlob,np.uint8),cv2.IMREAD_COLOR|cv2.IMREAD_IGNORE_ORIENTATION),cv2.COLOR_BGR2RGB)
 cmp=f["observed2dComparator"]; uv0=np.array([[np.mean([cmp[i]["x"] for i in ix]),np.mean([cmp[i]["y"] for i in ix])] for ix in ids])
 vis=np.array([min(cmp[i]["visibility"] for i in ix)for ix in ids]); tangent,mask=pixel_to_tangent(uv0,cam)
 mc,uv,valid=rectifier(cam,basis,room)
 data.append(dict(source=f["source"],native=native,cam=cam,mc=mc,uv=uv,valid=valid,tangent=tangent,uv0=uv0,vis=vis,mask=mask))
# Independent camera rays closest approach and reprojection comparator (not measured synchronized ground truth).
rays=[];orig=[]
for q in data:
 R=np.asarray(q["mc"]["R"]); T=np.asarray(q["mc"]["T"]).ravel()
 x=np.c_[q["tangent"],np.ones(15)]@R;x/=np.linalg.norm(x,axis=1)[:,None];rays.append(x);orig.append(T)
pts=[];seps=[]
for k in range(15):
 if not all(q["mask"][k] for q in data):pts.append([np.nan]*3);seps.append(np.nan);continue
 a,c=rays[0][k],rays[1][k]; s,t=np.linalg.lstsq(np.column_stack([a,-c]),orig[1]-orig[0],rcond=None)[0]
 x=orig[0]+s*a;y=orig[1]+t*c
 pts.append((x+y)/2 if min(s,t)>0 else [np.nan]*3);seps.append(np.linalg.norm(x-y))
pts=np.array(pts);seps=np.array(seps)
result={"archivedPairOnly":True,"arrivalSeparationSeconds":manifest["arrivalSeparationSeconds"],"physicalCaptureUncertaintySeconds":manifest["physicalCaptureUncertaintySeconds"],"geometry":{"medianClosestRayMm":float(np.nanmedian(seps)),"midHipClosestRayMm":float(seps[2]),"triangulatedMidHipHeightMm":float(pts[2,2]),"triangulatedMidHipInVoxel":bool(np.all(np.abs(pts[2]-np.asarray(config.CAPTURE_SPEC.SPACE_CENTER))<=np.asarray(config.CAPTURE_SPEC.SPACE_SIZE)/2))},"cases":[]}
print("GEOMETRY "+json.dumps(result["geometry"]),flush=True)
X,Y=np.meshgrid(np.arange(960),np.arange(512)); affine=torch.tensor([[1.,0.,0.],[0.,1.,0.]],device="cuda"); mean=torch.tensor([.485,.456,.406],device="cuda").view(1,3,1,1);std=torch.tensor([.229,.224,.225],device="cuda").view(1,3,1,1)
for target in [0,220,320]:
 images=[];cams=[];diag=[]
 for q in data:
  mc=dict(q["mc"]); t=q["tangent"]; v=(q["mask"] & (q["vis"]>=.45)); extent=t[v].max(0)-t[v].min(0); center=(t[v].max(0)+t[v].min(0))*.5
  if target:
   f=min(target/max(extent[1],.025),640/max(extent[0],.025));mc.update(fx=float(f),fy=float(f),cx=float(479.5-f*center[0]),cy=float(255.5-f*center[1]))
   xyz=np.stack([(X-mc["cx"])/f,(Y-mc["cy"])/f,np.ones_like(X)],axis=-1).reshape(-1,3)
   uv,valid=camera_points_to_uv(xyz,q["cam"]);uv=uv.reshape(512,960,2);valid=valid.reshape(512,960)
  else:
   uv,valid=q["uv"],q["valid"];f=mc["fx"]
  px=t*f+np.array([mc["cx"],mc["cy"]])
  diag.append({"source":q["source"],"focalPx":round(f,1),"nativeComparatorHeightPx":round(float(np.ptp(q["uv0"][v,1])*q["native"].shape[0]),1),"rectifiedComparatorHeightPx":round(float(np.ptp(px[v,1])),1),"validImageFraction":float(valid.mean()),"visibleComparatorJoints":int(v.sum()),"virtualPixels":px,"visible":v})
  images.append(rectify(q["native"],uv,valid));cams.append(mc)
 x=(torch.from_numpy(np.stack(images).transpose(0,3,1,2)).float().cuda()/255-mean)/std
 key=f"diagnostic-{target}"; start=time.perf_counter()
 with torch.inference_mode():
  hm=b(x).unsqueeze(0)
  for i,p in enumerate(diag):
   h=hm[0,i].detach().cpu().numpy(); maxima=h.reshape(15,-1).max(1); local=[]; errors=[]
   for k,pt in enumerate(p.pop("virtualPixels")):
    if not p["visible"][k]:continue
    xx,yy=np.rint(pt/4).astype(int); x0,x1=max(0,xx-3),min(240,xx+4);y0,y1=max(0,yy-3),min(128,yy+4)
    if x0<x1 and y0<y1:local.append(float(h[k,y0:y1,x0:x1].max()))
    j=np.unravel_index(np.argmax(h[k]),h[k].shape);errors.append(float(np.linalg.norm(np.array([j[1],j[0]])*4-pt)))
   p.pop("visible"); p.update(medianHeatmapMax=float(np.median(maxima)),medianComparatorLocalPeak=float(np.median(local)),medianGlobalPeakDistancePx=float(np.median(errors)))
  yy,_,centers,_,_=m(input_heatmaps=hm,meta={"seq":[key]},cameras={key:cams},resize_transform=affine)
  fused=yy[0].detach().cpu().numpy(); projections=[]
  for a in fused:
   if a[0,3]<0:continue
   world=room.points_to_display(a[:,:3]); e={}
   for q in data:
    uv,valid=project_display(world,q["cam"],basis)
    mask=valid & q["mask"] & (q["vis"]>=.45)
    error=np.linalg.norm((uv-q["uv0"])*np.array([q["native"].shape[1],q["native"].shape[0]]),axis=1)
    e[q["source"]]={"medianNativePx":float(np.median(error[mask])) if mask.any() else None,"validComparatorJoints":int(mask.sum())}
   projections.append({"finalConfidence":float(a[0,4]),"passesPublicationThreshold":bool(a[0,4]>=.3),"sameInputViewComparatorReprojection":e})

 torch.cuda.synchronize(); elapsed=time.perf_counter()-start
 ctr=centers[0].detach().cpu().numpy();out={"targetComparatorHeightPx":target,"views":diag,"maxRawProposal":float(ctr[:,4].max()),"topRawProposals":[float(v) for v in sorted(ctr[:,4],reverse=True)[:5]],"detectorAcceptedCount":int((ctr[:,3]>=0).sum()),"publicationAcceptedCount":sum(p["passesPublicationThreshold"] for p in projections),"localizedReprojection":projections,"elapsedSeconds":elapsed,"maxAllocatedMiB":float(torch.cuda.max_memory_allocated()/2**20)}
 result["cases"].append(out);print(json.dumps(out),flush=True)
 del x,hm,yy,centers
 for module in m.modules():
  if hasattr(module,"sample_grid"):module.sample_grid.clear()
(root/"actual-pair-native-diagnostic.numeric.json").write_text(json.dumps(result,indent=2))


