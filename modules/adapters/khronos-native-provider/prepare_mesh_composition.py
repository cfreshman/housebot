#!/usr/bin/env python3
"""Prepare genuine historical surface and strict-current native measured mesh for Khronos.
Native Fast-Quadric-Mesh-Simplification is optional display-candidate decimation only;
original mesh remains immutable. Native ChangeMerger performs the actual reconciliation.
"""
import argparse,datetime,hashlib,json,pathlib,struct,sys,time
import numpy as np
import trimesh
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def read(p):return json.loads(p.read_text())
def mesh(path):
 m=trimesh.load_mesh(path,process=False,maintain_order=True)
 if not isinstance(m,trimesh.Trimesh):raise ValueError("expected actual measured triangular surface")
 xyz=np.array(m.vertices,dtype=np.float64,copy=True);faces=np.array(m.faces,dtype=np.int32,copy=True);color=np.array(m.visual.vertex_colors,dtype=np.uint8,copy=True)
 if len(xyz)==0 or len(faces)==0 or not np.isfinite(xyz).all() or color.shape!=(len(xyz),4):raise ValueError("bad source mesh")
 if faces.min()<0 or faces.max()>=len(xyz):raise ValueError("bad source faces")
 return xyz,faces,color
def write_mesh(path,xyz,faces,color):
 d=np.dtype([("xyz","<f4",(3,)),("rgba","u1",(4,))]);records=np.empty(len(xyz),dtype=d);records["xyz"]=xyz;records["rgba"]=color
 with path.open("wb") as f:f.write(struct.pack("<QQ",len(xyz),len(faces)));records.tofile(f);np.asarray(faces,dtype="<u4").tofile(f)
def prepare(a):
 started=time.perf_counter();r=read(a.prepared/"receipt.json");old_status=read(a.old_status);current_receipt=read(a.current_receipt)
 if current_receipt["evidence"]["candidateFrameSha256"]!=r["candidateFrameSha256"] or current_receipt["evidence"]["depthReceiptSha256"]!=r["sourceDepthReceiptSha256"]:raise ValueError("current surface does not match exact current ray evidence")
 if old_status.get("kind")=="accepted-current-room-map":
  if not old_status.get("isAuthoritative"):raise ValueError("previous composition not accepted")
  source=old_status["sourceCompositionReceipt"];sr=a.prior_composition_receipt or pathlib.Path(source["path"]);prev=read(sr)
  if sha(sr)!=source["sha256"] or prev["kind"]!="native-khronos-current-historical-composition-candidate":raise ValueError("previous native composition provenance mismatch")
  old_asset=next(x for x in old_status["canonicalAssets"] if x["name"]=="composed-native-candidate.ply")
  if old_asset["sha256"]!=a.old_sha256:raise ValueError("previous measured composition mismatch")
  if old_status["frameTransform"]["sha256"]!=sha(a.normal_to_station) or old_status["captureFinishedUnixMs"]*1000000!=a.prior_upper_ns:raise ValueError("previous accepted frame/time mismatch")
  old_counts=(prev["composed"]["vertex"],prev["composed"]["face"])
 else:
  if old_status["state"]!="completed" or old_status["canonicalChanged"] or old_status["coordinateFrame"]!="normal scan original COLMAP world":raise ValueError("historical source not original measured surface")
  old_counts=(old_status["vertices"],old_status["faces"])
 current_file=a.current_receipt.parent/"mesh.ply";expected=next(x["sha256"] for x in current_receipt["artifacts"] if x["name"]=="mesh.ply")
 if sha(current_file)!=expected:raise ValueError("actual current native surface changed")
 old_sha=sha(a.old_mesh)
 if old_sha!=a.old_sha256:raise ValueError("actual historical source changed")
 if not a.prior_upper_ns<r["latestCaptureCreatedUnixMs"]*1000000:raise ValueError("historical mesh not before current capture")
 N=np.array(read(a.normal_to_station)["matrix_column_vector"],float);J=np.array(read(a.joint_to_station)["matrix_column_vector"],float);T=np.linalg.inv(J)@N
 if not np.isfinite(T).all() or not np.allclose(T[3],[0,0,0,1]) or np.linalg.det(T[:3,:3])<=0:raise ValueError("bad existing frame transform")
 # Original exact source order is kept, candidate simplification is explicitly separate.
 old_xyz,old_faces,old_color=mesh(a.old_mesh)
 if (len(old_xyz),len(old_faces))!=old_counts:raise ValueError("historical measured source size mismatch")
 old_xyz=old_xyz@T[:3,:3].T+T[:3,3]
 orig_vertices,orig_faces=len(old_xyz),len(old_faces)
 out=a.out;out.mkdir(parents=True,exist_ok=False)
 simp=None
 if a.target_faces and a.target_faces<orig_faces:
  sys.path.insert(0,str(a.simplifier_path));import fast_simplification
  # Released native C++ quadric-error collapse/replay. Mapping is actual native
  # collapse correspondence; do not claim original per-vertex ray classification.
  v,f,collapses=fast_simplification.simplify(np.ascontiguousarray(old_xyz),np.ascontiguousarray(old_faces),target_count=a.target_faces,return_collapses=True)
  vr,fr,mapping=fast_simplification.replay_simplification(np.ascontiguousarray(old_xyz),np.ascontiguousarray(old_faces),collapses)
  initial_shape={"vertices":len(v),"faces":len(f)}
  replay_shape={"vertices":len(vr),"faces":len(fr)}
  replay_identical=len(vr)==len(v) and np.array_equal(fr,f) and np.allclose(vr,v,rtol=1e-5,atol=1e-5)
  # Native replay itself supplies the exact mapping and topology; do not mix simplify topology with replay correspondence.
  v,f=vr,fr
  print(json.dumps({"nativeInitialSimplify":initial_shape,"nativeReplay":replay_shape,"identical":replay_identical}),flush=True)
  mapping=np.asarray(mapping,dtype=np.int64);good=(mapping>=0)&(mapping<len(v))
  if len(mapping)!=orig_vertices:raise ValueError("native collapse correspondence size mismatch")
  # Color attribute aggregation follows the native collapse mapping only.
  count=np.bincount(mapping[good],minlength=len(v));summed=np.zeros((len(v),4),float);np.add.at(summed,mapping[good],old_color[good])
  if np.any(count==0):raise ValueError("native replay vertices lack source color correspondence")
  color=np.clip(np.rint(summed/count[:,None]),0,255).astype(np.uint8)
  # Original source vertices not mapped by native collapse remain measured points. Preserve them without inventing faces.
  unmapped=int((~good).sum())
  if unmapped:
   indices=np.flatnonzero(~good);mapping[indices]=np.arange(len(v),len(v)+len(indices));v=np.concatenate([v,old_xyz[indices]]);color=np.concatenate([color,old_color[indices]])
  print(json.dumps({"nativeUnmappedOriginalVerticesRetained":unmapped,"candidateVertices":len(v),"candidateFaces":len(f)}),flush=True)
  np.save(out/"original-to-qem-candidate-vertex.npy",mapping,allow_pickle=False)
  np.save(out/"native-qem-collapses.npy",collapses,allow_pickle=False)
  old_xyz,old_faces,old_color=v,f,color
  simp={"algorithm":"Fast Quadric Mesh Simplification native C++ (published Python wrapper)","upstream":"https://github.com/pyvista/fast-simplification","version":fast_simplification.__version__,"targetFaces":a.target_faces,"actualVertices":len(v),"actualFaces":len(f),"nativeCollapseMappingSha256":sha(out/"original-to-qem-candidate-vertex.npy"),"nativeCollapseHistorySha256":sha(out/"native-qem-collapses.npy"),"sourceVerticesMapped":int(good.sum()),"unmappedOriginalVerticesRetained":unmapped,"initialNativeSimplify":initial_shape,"nativeReplay":replay_shape,"nativeReplayIdenticalToSimplify":replay_identical,"scope":"simplified display candidate only; original mesh unchanged, no per-original-vertex change claim"}
 # Keep the large current mesh out of memory during the native historical collapse/replay.
 write_mesh(out/"old-mesh.bin",old_xyz,old_faces,old_color)
 old_candidate_vertices,old_candidate_faces=len(old_xyz),len(old_faces)
 del old_xyz,old_faces,old_color
 if simp is not None:
  del v,f,vr,fr,mapping,good,count,summed,color,collapses
 cur_xyz,cur_faces,cur_color=mesh(current_file)
 write_mesh(out/"current-mesh.bin",cur_xyz,cur_faces,cur_color)
 receipt={"schema":1,"kind":"historical-current-mesh-native-composition-input","mapModified":False,"isAuthoritative":False,"candidateFrameSha256":r["candidateFrameSha256"],"currentNativeDepthSha256":r["sourceDepthReceiptSha256"],"currentRayInputReceiptSha256":sha(a.prepared/"receipt.json"),"oldMeshSha256":old_sha,"oldStatusSha256":sha(a.old_status),"oldOriginalVertices":orig_vertices,"oldOriginalFaces":orig_faces,"oldNormalToStationSha256":sha(a.normal_to_station),"jointToStationSha256":sha(a.joint_to_station),"normalToJointMatrixColumnVector":T.tolist(),"oldPriorObservationUpperBoundNs":a.prior_upper_ns,"oldPriorBoundSource":a.prior_bound_source,"currentNativeSurfaceReceiptSha256":sha(a.current_receipt),"currentNativeMeshSha256":expected,"currentVertices":len(cur_xyz),"currentFaces":len(cur_faces),"oldCandidateVertices":old_candidate_vertices,"oldCandidateFaces":old_candidate_faces,"simplification":simp,"oldMeshBinarySha256":sha(out/"old-mesh.bin"),"currentMeshBinarySha256":sha(out/"current-mesh.bin"),"coordinateFrame":"same unscaled joint candidate map units","captureTime":None,"scope":"Existing measured historical surface or previous accepted native composed map transformed using exact known map transforms, current strict-only native Voxblox measured surface, no original archive mutation or authoritative map merge","preparationSeconds":time.perf_counter()-started}
 (out/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
 print(json.dumps({k:receipt[k] for k in ("oldOriginalVertices","oldOriginalFaces","oldCandidateVertices","oldCandidateFaces","currentVertices","currentFaces","simplification","preparationSeconds")},indent=2))
def main():
 p=argparse.ArgumentParser()
 for n in ("prepared","old-mesh","old-status","normal-to-station","joint-to-station","current-receipt","out","simplifier-path"):p.add_argument("--"+n,type=pathlib.Path,required=True)
 p.add_argument("--prior-composition-receipt",type=pathlib.Path);p.add_argument("--old-sha256",required=True);p.add_argument("--prior-upper-ns",type=int,required=True);p.add_argument("--prior-bound-source",required=True);p.add_argument("--target-faces",type=int,default=60000);a=p.parse_args();prepare(a)
if __name__=="__main__":main()
