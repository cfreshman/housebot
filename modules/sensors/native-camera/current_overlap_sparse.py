import sys,time,json,zipfile,hashlib
from pathlib import Path
from learned_pair import fit,validate,block_hold,LoFTR,torch,cv2,np,sha
from learned_normal_light_pair import frame
from scipy.spatial import Delaunay
from overlap_camera_lens import camera_points_to_uv
def interp(src,dst,points):
 # Interpolate only inside local, nondegenerate, observed feature triangles. No extrapolation.
 tri=Delaunay(src);idx=tri.find_simplex(points);valid=idx>=0;out=np.full((len(points),2),np.nan)
 for i,k in enumerate(idx):
  if k<0:continue
  ids=tri.simplices[k];a=src[ids];b=dst[ids]
  edges=np.linalg.norm(a-np.roll(a,1,axis=0),axis=1)
  if edges.max()>24 or edges.min()<1:valid[i]=False;continue
  T=tri.transform[k];v=T[:2]@(points[i]-T[2]);weights=np.r_[v,1-v.sum()]
  if (weights<-.0001).any():valid[i]=False;continue
  # A huge/singular local affine is not stable evidence.
  A=np.column_stack([a[1]-a[0],a[2]-a[0]]);B=np.column_stack([b[1]-b[0],b[2]-b[0]])
  try:sv=np.linalg.svd(B@np.linalg.inv(A),compute_uv=False)
  except np.linalg.LinAlgError:valid[i]=False;continue
  if sv[0]>5 or sv[-1]<.15:valid[i]=False;continue
  out[i]=weights@b
 return out,valid
def flow(src,dst,points):
 z,ok=interp(src,dst,points);back=np.full_like(points,np.nan);q=np.where(ok)[0]
 if len(q):
  r,v=interp(dst,src,z[q]);back[q]=r;ok[q]&=v
 ok&=np.linalg.norm(back-points,axis=1)<=2
 return z,ok
def main():
 root=Path(__file__).parent;current,bank,sparse,out,bridge=map(str,sys.argv[1:]);start=time.monotonic()
 with zipfile.ZipFile(current) as z,zipfile.ZipFile(bank) as bz,zipfile.ZipFile(sparse) as sz:
  m=json.loads(z.read('manifest.json'));bm=json.loads(bz.read('manifest.json'));sm=json.loads(sz.read('manifest.json'))
  assert m['mapFrameSha256']==sm['mapFrameSha256']==bm['scanFrameTransformSha256'] and sm['parentBankJobId']==bm['jobId'] and sm['currentJobId']==m['jobId'] and sm['bridgeSourceId']==bridge
  for k,v in m['files'].items():assert sha(z.read(k))==v
  q=m['query'];r=next(x for x in m['references'] if x['sourceId']==bridge);rb=z.read(r['registration']);reg=json.loads(rb.decode('utf-8-sig'));assert sha(rb)==sm['bridgeRegistrationSha256']==r['authority']['registrationSha256'] and r['authority']['validCameraGeometry']
  qb=z.read(q['image']);lb=z.read(r['image']);assert sha(qb)==q['frame']['sha256'] and sha(lb)==r['frame']['sha256']
  qt,qsz,qmodel=frame(qb);lt,lsz,lmodel=frame(lb);R=np.asarray(reg['R_world_to_camera']);t=np.asarray(reg['t_world_to_camera'])
  refs={str(b['scanView']):b for b in bm['references']}
  # Rank by genuine measured landmarks in the already calibrated bridge frustum, with measured
  # view-11 overlap used only for retrieval (prior proven bridge feature match), not pose acceptance.
  prior=set(p[0] for p in sm['references']['11']['observations']);vis={};scores=[]
  for k,b in sm['references'].items():
   if not b['observations']:continue
   row=np.asarray(b['observations']);X=row[:,3:6];uv,ok=camera_points_to_uv(X@R.T+t,reg)
   ok&=((uv>.025)&(uv<.975)).all(1);vis[k]=(row[ok],uv[ok]*np.array(lmodel))
   ids=set(row[ok,0].astype(int));common=len(ids & prior);scores.append((common,len(ids),k))
  ranked=sorted(scores,reverse=True);chosen=['11']+[k for a,b,k in ranked if k!='11'][:2]
  model=LoFTR(pretrained=None).eval().cpu();ck=torch.load(root/'models/loftr_indoor.ckpt',map_location='cpu',weights_only=True);model.load_state_dict(ck['state_dict'],strict=True)
  def pair(x,y):
   with torch.inference_mode():o=model({'image0':x,'image1':y})
   a,b,c=(o[k].cpu().numpy() for k in ('keypoints0','keypoints1','confidence'));good=c>=.2;return a[good],b[good]
  qa,la=pair(qt,lt);seen={};reports={}
  for k in chosen:
   ref=refs[k];raw=bz.read(ref['file']);assert sha(raw)==ref['sha256']==sm['references'][k]['sha256'];rt,rsz,rmodel=frame(raw)
   lxy,rxy=pair(lt,rt);rows,expected=vis[k];src=rows[:,1:3]*np.array(rmodel)
   got,ok=flow(rxy,lxy,src);err=np.linalg.norm(got-expected,axis=1)*1280/lmodel[0];ok&=err<=6
   count=int(ok.sum());idx=np.where(ok)[0];target,tok=flow(la,qa,got[idx]);accepted=0
   for i,uv,v in zip(idx,target,tok):
    if not v:continue
    pid=int(rows[i,0]);X=rows[i,3:6];cost=float(err[i]);prev=seen.get(pid)
    if prev is None or cost<prev[2]:seen[pid]=(X,uv,cost,k)
    accepted+=1
   reports[k]={'dense':len(lxy),'measuredVisible':len(rows),'confirmedBridgeProjection':count,'linkedQuery':accepted}
  # Deduplicate measured world ID AND local 12px image block; split by fixed point ID, never per reference.
  uniq={}
  for pid,(X,uv,err,k) in sorted(seen.items(),key=lambda z:z[1][2]):
   key=tuple((uv//12).astype(int))
   if key not in uniq:uniq[key]=(pid,X,uv,err,k)
  rows=list(uniq.values());w,h=qsz;xx=np.asarray([v[1] for v in rows]);yy=np.asarray([v[2] for v in rows])*np.array([w/qmodel[0],h/qmodel[1]]) if rows else np.empty((0,2))
  hold=np.array([int.from_bytes(hashlib.blake2s(str(v[0]).encode(),digest_size=2).digest(),'big')%4==0 for v in rows],bool);tr=~hold
  result={'jobId':m['jobId'],'sparseJobId':sm['jobId'],'sourceId':q['sourceId'],'querySha256':q['frame']['sha256'],'queryObservedAt':q['frame']['observedAt'],'bridgeSourceId':bridge,'bridgeFrameSha256':r['frame']['sha256'],'bridgeGeneration':r['authority']['registrationGeneration'],'bridgeRegistrationSha256':sha(rb),'mapFrameSha256':sm['mapFrameSha256'],'points3DSha256':sm['points3DSha256'],'imagesSha256':sm['imagesSha256'],'rankedReferences':ranked[:8],'referenceReports':reports,'queryBridgeDense':len(qa),'uniqueExact3DLandmarks':len(rows),'trainCount':int(tr.sum()),'holdoutCount':int(hold.sum()),'method':'exact COLMAP 3D landmarks transferred by local bounded bidirectional interpolated observed image correspondences; independent calibrated bridge projection confirmed, fixed ID holdout','state':'insufficient-geometry','worldGeometryEligible':False}
  if len(rows)>=18 and tr.sum()>=12 and hold.sum()>=6:
   c=fit(xx[tr],yy[tr],w,h)
   if c:
    _,v=c;train=validate(v,xx[tr],yy[tr],w,h);held=validate(v,xx[hold],yy[hold],w,h)
    ok=train['inliers']>=18 and train['cells']>=4 and held['inliers']>=6 and held['cells']>=3 and held['inliers']/held['total']>=.15 and train['median']<6 and held['median']<6 and held['p90']<14
    result.update(train=train,heldout=held,hypothesis={'rvec':v[:3].tolist(),'tvec':v[3:6].tolist(),'focalPx':float(v[6]),'radialK1':float(v[7]),'width':w,'height':h,'independentGeometryVerified':bool(ok)},state='candidate-await-distinct-current-witness' if ok else 'insufficient-geometry')
 result['seconds']=time.monotonic()-start;out=Path(out);out.write_text(json.dumps(result,allow_nan=False));out.chmod(0o600);print(json.dumps(result,allow_nan=False))
if __name__=='__main__':main()

