"""Native OctoMap readback on historical sparse landmarks in exact joint frame.
Historical sparse track membership is only provenance, not truth that a surface
moved. Unknown is reported separately; known free is evidence for downstream
standard change detection, never an automatic deletion or current-map promotion.
"""
import argparse,collections,hashlib,json,pathlib,struct,subprocess,sys
import numpy as np
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def main():
 a=argparse.ArgumentParser();a.add_argument('--candidate',type=pathlib.Path,required=True);a.add_argument('--source-job',type=pathlib.Path,required=True);a.add_argument('--occupancy-receipt',type=pathlib.Path,required=True);a.add_argument('--native-query',type=pathlib.Path,required=True);a.add_argument('--out',type=pathlib.Path,required=True);v=a.parse_args()
 c=v.candidate.resolve();spec=json.loads((v.source_job/'job.json').read_text());rec=json.loads(v.occupancy_receipt.read_text());frame=spec['identity']['candidateFrameSha256'];assert rec['evidence']['candidateMapFrameSha256']==frame
 model=c/'sparse';hashes={k:sha(model/k) for k in ('cameras.bin','images.bin','points3D.bin','rigs.bin','frames.bin')};assert hashlib.sha256(canonical(hashes)).hexdigest()==frame and rec['evidence']['sourceSparseSha256']==hashes
 artifact=next(x for x in rec['artifacts'] if x['name']=='occupancy.ot');ot=v.occupancy_receipt.parent/artifact['name'];assert sha(ot)==artifact['sha256']
 longs=set((c/'new-frames.txt').read_text().splitlines());shorts=set((c/'short-frames.txt').read_text().splitlines());groups={x['id']:('short' if x['name'] in shorts else 'long' if x['name'] in longs else 'old') for x in spec['imageEvidence']}
 xyz=[];labels=[];point_ids=[]
 with (model/'points3D.bin').open('rb') as f:
  def rd(fmt):
   b=f.read(struct.calcsize('<'+fmt));assert len(b)==struct.calcsize('<'+fmt);return struct.unpack('<'+fmt,b)
  for _ in range(rd('Q')[0]):
   i,x,y,z,*_=rd('QdddBBBd');track=rd('Q')[0];obs={groups[rd('ii')[0]] for k in range(track)}
   if 'old' not in obs:continue
   xyz.append((x,y,z));labels.append('old-only' if obs=={'old'} else 'old-and-latest' if 'long' in obs else 'old-and-earlier-short');point_ids.append(i)
  assert not f.read(1)
 pts=np.asarray(xyz,dtype='<f4');assert len(pts)>0 and np.isfinite(pts).all()
 v.out.mkdir(exist_ok=False,parents=True);q=v.out/'query-points.bin';states=v.out/'native-states.bin'
 with q.open('wb') as f:f.write(struct.pack('<I',len(pts)));f.write(pts.tobytes())
 r=subprocess.run([str(v.native_query.resolve()),str(ot),str(q),str(states)],capture_output=True,text=True,check=True);native=json.loads(r.stdout);s=np.fromfile(states,dtype=np.uint8);assert len(s)==len(labels) and set(s)<=set((0,1,2));state={0:'unknown',1:'knownFree',2:'occupied'};result={}
 for name in sorted(set(labels)):
  mask=np.array(labels)==name;result[name]={'points':int(mask.sum()),**{n:int((s[mask]==k).sum()) for k,n in state.items()}}
 doc={'scope':'Actual historical sparse landmarks, native OctoMap current posterior query, same calibrated unscaled joint frame. Unknown is not free; known-free is possible change evidence, not ground-truth disappearance or deletion. Sparse track positions estimated jointly, semantic identity not inferred.','candidateFrameSha256':frame,'sourceSparseSha256':hashes,'occupancyReceiptSha256':sha(v.occupancy_receipt),'occupancyMapSha256':sha(ot),'nativeQueryExecutableSha256':sha(v.native_query),'queryPointsSha256':sha(q),'nativeStatesSha256':sha(states),'native':native,'historicalTrackGroups':result,'mapModified':False}
 (v.out/'receipt.json').write_text(json.dumps(doc,indent=2)+'\n');print(json.dumps(doc,indent=2))
if __name__=='__main__':main()

