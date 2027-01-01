"""Additive native occupancy artifact producer for completed calibrated dense scan candidates.

No display geometry changes, no promotion, no live state, no metric-unit claim.
Requires native OctoMap integration/export executables compiled from official release.
"""
import argparse,datetime,hashlib,json,pathlib,struct,subprocess,tempfile
import numpy as np
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def canonical(q):return json.dumps(q,sort_keys=True,separators=(',',':')).encode()
def main():
 p=argparse.ArgumentParser();p.add_argument('--candidate',type=pathlib.Path,required=True);p.add_argument('--model',type=pathlib.Path);p.add_argument('--depth-receipt',type=pathlib.Path,required=True);p.add_argument('--frame-contract',type=pathlib.Path,required=True);p.add_argument('--integrator',type=pathlib.Path,required=True);p.add_argument('--exporter',type=pathlib.Path,required=True);p.add_argument('--resolution',type=float,required=True);a=p.parse_args()
 assert np.isfinite(a.resolution) and a.resolution>0
 root=a.candidate.resolve();receipt=a.depth_receipt.resolve();assert receipt.is_relative_to(root);dr=json.loads(receipt.read_text());fc=json.loads(a.frame_contract.read_text());sparse=a.model.resolve() if a.model else root/'sparse';assert sparse.is_relative_to(root)
 hashes={name:sha(sparse/name) for name in ('cameras.bin','images.bin','points3D.bin','rigs.bin','frames.bin')}
 frame_sha=hashlib.sha256(canonical(hashes)).hexdigest();assert fc['joint_candidate_content_sha256']==frame_sha and fc['source_file_sha256']==hashes
 views=[];ids=set()
 for row in dr['viewrows']:
  i=int(row['image_id']);assert i not in ids;ids.add(i);f=(receipt.parent/row['file']).resolve();assert f.is_relative_to(receipt.parent) and sha(f)==row['sha256'];views.append({'imageId':i,'group':row.get('group'),'path':str(f.relative_to(root)),'sha256':row['sha256']})
 evidence={'algorithm':'OctoMap 1.9.8','gitCommit':'d417c181868be79931ec94fd1a407c323e9f0fd3','resolutionMapUnits':a.resolution,'candidateMapFrameSha256':frame_sha,'sourceSparseSha256':hashes,'depthReceiptSha256':sha(receipt),'views':views,'integratorSha256':sha(a.integrator),'exporterSha256':sha(a.exporter)}
 key=hashlib.sha256(canonical(evidence)).hexdigest();output=root/'occupancy-candidates';output.mkdir(exist_ok=True);destination=output/key
 if destination.exists():
  m=json.loads((destination/'receipt.json').read_text());assert m['evidence']==evidence and all(sha(destination/q['name'])==q['sha256'] for q in m['artifacts']);print('verified-existing',destination);return
 with tempfile.TemporaryDirectory(prefix='.occupancy-stage-',dir=output) as td:
  t=pathlib.Path(td);scan=t/'scans.bin';rays=t/'no-evaluation-rays.bin';hit=t/'no-evaluation-hits.bin';ot=t/'occupancy.ot';bt=t/'occupancy.bt';n=0
  with scan.open('wb') as f:
   f.write(struct.pack('<I',len(views)))
   for view in views:
    q=np.load(root/view['path']);z=q['depth'];R=q['R'];trans=q['t'];K=q['K'];mask=q['valid']&(z>0)&np.isfinite(z);y,x=np.nonzero(mask);pix=np.c_[x,y,np.ones(len(x))];xyz=(pix@np.linalg.inv(K).T*z[y,x,None]-trans)@R;origin=-trans@R
    assert np.isfinite(xyz).all() and np.isfinite(origin).all() and np.allclose(R.T@R,np.eye(3),atol=1e-5) and np.linalg.det(R)>0
    f.write(origin.astype('<f4').tobytes());f.write(struct.pack('<I',len(xyz)));f.write(xyz.astype('<f4').tobytes());n+=len(xyz)
  assert n>0;rays.write_bytes(struct.pack('<I',0));run=subprocess.run([str(a.integrator.resolve()),str(a.resolution),str(scan),str(rays),str(ot),str(hit)],capture_output=True,text=True,check=True)
  verified=subprocess.run([str(a.exporter.resolve()),str(ot),str(bt)],capture_output=True,text=True,check=True);verify=json.loads(verified.stdout);assert verify['classificationDisagreement']==verify['missingLeafCenter']==0 and verify['outsideUnknownReadback']
  m={'schema':1,'kind':'scan-candidate-occupancy','candidateKey':key,'status':'candidate-only','isAuthoritative':False,'processedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'captureTime':None,'captureTimeReason':'No independently validated common clock; source image evidence IDs retained.','coordinateFrame':'joint COLMAP candidate map frame; unscaled reconstruction units, not meters','evidence':evidence,'trainingPointCount':n,'unknownPolicy':'Missing/unobserved nodes are unknown, never free. .ot retains posterior; .bt stores occupied/free class only. Static visual representation unchanged.','nativeIntegration':run.stderr.strip(),'readback':verify,'artifacts':[{ 'name':q.name,'sha256':sha(q),'bytes':q.stat().st_size} for q in (ot,bt)]}
  (t/'receipt.json').write_text(json.dumps(m,indent=2)+'\n')
  for q in (scan,rays,hit):q.unlink()
  t.rename(destination);print('created',destination);print(json.dumps({k:m[k] for k in ('candidateKey','trainingPointCount','readback','artifacts')},indent=2))
if __name__=='__main__':main()
