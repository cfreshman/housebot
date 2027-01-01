#!/usr/bin/env python3
"""Compare native Khronos point observations to the identical historical OctoMap landmark subset.
Both use same strict current native depth receipt, different ray density (Khronos raster stride).
No deletion decisions or map mutation.
"""
import argparse,pathlib,json,hashlib,struct,csv,collections,numpy as np
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument("--khronos",type=pathlib.Path,required=True);p.add_argument("--octomap-query",type=pathlib.Path,required=True);p.add_argument("--out",type=pathlib.Path,required=True);a=p.parse_args()
 k=json.loads(a.khronos.read_text());o=json.loads((a.octomap_query/"receipt.json").read_text())
 if k["evidence"]["candidateFrameSha256"]!=o["candidateFrameSha256"]:raise ValueError("frame identity mismatch")
 prep=pathlib.Path(k["preparedEvidencePath"]);ir=json.loads((prep/"receipt.json").read_text());occ=a.octomap_query.parent/"receipt.json";occr=json.loads(occ.read_text())
 if sha(occ)!=o["occupancyReceiptSha256"] or occr["evidence"]["depthReceiptSha256"]!=ir["sourceDepthReceiptSha256"]:raise ValueError("native depth receipt mismatch")
 b=(a.octomap_query/"query-points.bin").read_bytes();n=struct.unpack("<I",b[:4])[0];q=np.frombuffer(b[4:],"<f4").reshape(n,3);old=np.frombuffer((a.octomap_query/"native-states.bin").read_bytes(),np.uint8)
 if len(old)!=n or sha(a.octomap_query/"query-points.bin")!=o["queryPointsSha256"] or sha(a.octomap_query/"native-states.bin")!=o["nativeStatesSha256"]:raise ValueError("historical occupancy artifact hash mismatch")
 cur=np.loadtxt(prep/"queries.tsv",usecols=(3,4,5),dtype=np.float32);ids=[x.split()[0] for x in (prep/"queries.tsv").read_text().splitlines()];by={}
 for i,v in enumerate(cur):by.setdefault(v.tobytes(),[]).append(i)
 match=[by.get(v.tobytes(),[]) for v in q]
 if any(len(x)!=1 for x in match):raise ValueError("historical subset ambiguous or different")
 indices=[x[0] for x in match];lookup={0:"unknown",1:"known-free",2:"occupied"}
 comparisons={}
 for profile in k["evidence"]["profiles"]:
  rows=list(csv.DictReader((a.khronos.parent/(profile+"-states.tsv")).open(),delimiter="\t"))
  if len(rows)!=len(cur) or any(row["point_id"]!=ids[i] for i,row in enumerate(rows)):raise ValueError("native source ID mismatch")
  cross=collections.Counter();groups=collections.defaultdict(collections.Counter)
  for i,j in enumerate(indices):
   row=rows[j];st=row["native_state"];oc=lookup[int(old[i])];cross[st+"|"+oc]+=1;groups[row["group"]][st]+=1
  comparisons[profile]={"samePointCrossTab":dict(cross),"historicalSubsetKhronosGroups":{g:dict(v) for g,v in groups.items()}}
 report={"schema":1,"kind":"native-current-change-and-occupancy-comparison","scope":"Identical historical landmark coordinates (matched exact float32) from same native calibrated depth receipt, not identical ray density: Khronos explicit 4px raster extraction; OctoMap complete native valid depth. Disagreement is evidence, not ground-truth objects or deletion authority.","mapModified":False,"isAuthoritative":False,"matchedHistoricalSubset":n,"fullKhronosQueryCount":len(cur),"candidateFrameSha256":ir["candidateFrameSha256"],"sourceDepthReceiptSha256":ir["sourceDepthReceiptSha256"],"khronosRayRasterStride":ir["rayRasterStride"],"khronosRays":ir["validRays"],"fullNativeValidPixels":ir["fullValidPixels"],"nativeKhronosReceiptSha256":sha(a.khronos),"nativeOctomapQueryReceiptSha256":sha(a.octomap_query/"receipt.json"),"comparisons":comparisons}
 a.out.write_text(json.dumps(report,indent=2)+"\n");print(json.dumps(report,indent=2))
if __name__=="__main__":main()
