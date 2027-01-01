"""Portable native Voxblox candidate producer: calibrated depth receipt -> native TSDF/ESDF + mesh.
Explicit existing map frame and source evidence; no authoritative publication.
"""
import argparse,datetime,hashlib,json,pathlib,struct,subprocess,tempfile
import numpy as np
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':')).encode()
def main():
 p=argparse.ArgumentParser();p.add_argument('--candidate',type=pathlib.Path,required=True);p.add_argument('--model',type=pathlib.Path,required=True);p.add_argument('--depth-receipt',type=pathlib.Path,required=True);p.add_argument('--native',type=pathlib.Path,required=True);p.add_argument('--work-root',type=pathlib.Path,required=True);p.add_argument('--resolution',type=float,required=True);p.add_argument('--mode',choices=('simple','merged','fast'),default='merged');p.add_argument('--esdf',action='store_true');a=p.parse_args()
 root=a.candidate.resolve();model=a.model.resolve();receipt=a.depth_receipt.resolve();exe=a.native.resolve();assert model.is_relative_to(root) and receipt.is_relative_to(root) and np.isfinite(a.resolution) and a.resolution>0
 dr=json.loads(receipt.read_text());files={k:sha(model/k) for k in ('cameras.bin','images.bin','points3D.bin','rigs.bin','frames.bin')};frame=hashlib.sha256(canonical(files)).hexdigest();assert dr['candidateFrameSha256']==frame and dr['sourceSparseSha256']==files
 views=[];seen=set()
 for q in dr['viewrows']:
  i=int(q['image_id']);f=(receipt.parent/q['file']).resolve();assert i not in seen and f.is_relative_to(receipt.parent) and sha(f)==q['sha256'];seen.add(i);views.append({'imageId':i,'path':str(f.relative_to(root)),'sha256':q['sha256'],'sourceSha256':q.get('sourceSha256'),'nativeDepthSha256':q.get('nativeDepthSha256')})
 keydata={'algorithm':'official Voxblox native C++ merged/simple/fast projective TSDF integration and native marching cubes','sourceCommit':'c8066b04075d2fee509de295346b1c0b788c4f38','candidateFrameSha256':frame,'depthReceiptSha256':sha(receipt),'sourceSparseSha256':files,'nativeExecutableSha256':sha(exe),'voxelMapUnits':a.resolution,'mode':a.mode,'esdf':a.esdf,'views':views}
 key=hashlib.sha256(canonical(keydata)).hexdigest();parent=root/'voxblox-candidates';parent.mkdir(exist_ok=True);dest=parent/key
 if dest.exists():
  m=json.loads((dest/'receipt.json').read_text());assert m['evidence']==keydata and all(sha(dest/q['name'])==q['sha256'] for q in m['artifacts']);print('verified-existing',dest);return
 def geometry(q):
  d=np.load(root/q['path']);z=d['depth'];y,x=np.nonzero(d['valid']&(z>0)&np.isfinite(z));K=d['K'];R=d['R'];t=d['t'];xyz=np.c_[x,y,np.ones(len(x))]@np.linalg.inv(K).T*z[y,x,None];T=np.c_[R.T,-R.T@t];rgb=d['rgb'][y,x];assert np.isfinite(xyz).all() and np.isfinite(T).all() and np.allclose(R.T@R,np.eye(3),atol=1e-5) and np.linalg.det(R)>0;return T,xyz,rgb
 maxray=0;total=0
 for q in views:
  T,X,C=geometry(q)
  if len(X):maxray=max(maxray,float(np.linalg.norm(X,axis=1).max()));total+=len(X)
 assert total>0
 # Native working files can be kept outside deep candidate paths on Windows.
 stage_root=a.work_root.resolve();stage_root.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix='housebot-voxblox-',dir=stage_root) as td:
  t=pathlib.Path(td);scan=t/'scans.bin';mesh=t/'mesh.ply';tsdf=t/'tsdf.vxblx';esdf=t/'esdf.vxblx'
  with scan.open('wb') as f:
   f.write(struct.pack('<If',len(views),maxray+a.resolution))
   for q in views:
    T,xyz,rgb=geometry(q);f.write(T.astype('<f4').tobytes());f.write(struct.pack('<I',len(xyz)));buf=np.empty(len(xyz),dtype=[('xyz','<f4',(3,)),('rgb','u1',(3,))]);buf['xyz']=xyz;buf['rgb']=rgb;f.write(buf.tobytes())
  result=subprocess.run([str(exe),str(a.resolution),a.mode,str(scan),str(mesh),str(tsdf),str(esdf) if a.esdf else '-'],capture_output=True,text=True,check=True);native=json.loads(result.stdout.strip().splitlines()[-1]);assert native['points']==total and native['views']==len(views) and mesh.stat().st_size>0
  import shutil,os
  with tempfile.TemporaryDirectory(prefix='.voxblox-stage-',dir=parent) as tmp:
   q=pathlib.Path(tmp);artifacts=[]
   for x in (mesh,tsdf,esdf):
    if x.exists():
     y=q/x.name;shutil.copyfile(x,y);assert sha(y)==sha(x);artifacts.append({'name':y.name,'bytes':y.stat().st_size,'sha256':sha(y)})
   m={'schema':1,'kind':'scan-candidate-native-voxblox','candidateKey':key,'status':'candidate-only-awaiting-independent-comparison','isAuthoritative':False,'processedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'captureTime':None,'coordinateFrame':'joint COLMAP candidate map, unscaled coordinates','evidence':keydata,'nativeResult':native,'unknownPolicy':'Surface-only TSDF/ESDF; unobserved cells remain unknown. No free-space claim or display promotion.','artifacts':artifacts}
   (q/'receipt.json').write_text(json.dumps(m,indent=2)+'\n');os.rename(q,dest);print('created',dest);print(json.dumps({'key':key,'native':native,'artifacts':artifacts},indent=2))
if __name__=='__main__':main()
