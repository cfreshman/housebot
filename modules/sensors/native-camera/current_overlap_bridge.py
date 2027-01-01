import sys,time,json,hashlib,zipfile,io
from pathlib import Path
from learned_pair import fit,validate,block_hold,dense_world,LoFTR,torch,cv2,np,sha
from learned_normal_light_pair import frame
from overlap_camera_lens import camera_points_to_uv
def main():
 root=Path(__file__).parent;current,bank,depth,out,bridge=map(str,sys.argv[1:]);start=time.monotonic()
 with zipfile.ZipFile(current) as z,zipfile.ZipFile(bank) as bz,zipfile.ZipFile(depth) as dz:
  m=json.loads(z.read('manifest.json'));bm=json.loads(bz.read('manifest.json'));dm=json.loads(dz.read('manifest.json'))
  assert m['mapFrameSha256']==dm['mapFrameSha256']==bm['scanFrameTransformSha256'] and dm['parentRetrievalJobId']==bm['jobId'] and dm['depthValidation']['eligibleForDenseTransfer']
  for k,v in m['files'].items():assert sha(z.read(k))==v
  q=m['query'];r=next(x for x in m['references'] if x['sourceId']==bridge);ref=next(x for x in bm['references'] if x['scanView']==dm['scanView'])
  raw=dz.read('metric-depth.npz');assert sha(raw)==dm['depthSha256'];geo=np.load(io.BytesIO(raw),allow_pickle=False)
  qb=z.read(q['image']);lb=z.read(r['image']);rb=bz.read(ref['file']);regbytes=z.read(r['registration']);reg=json.loads(regbytes.decode('utf-8-sig'));assert sha(rb)==dm['referenceSha256']==ref['sha256'] and sha(lb)==r['authority']['frameSha256']==r['frame']['sha256'] and sha(regbytes)==r['authority']['registrationSha256'] and r['authority']['validCameraGeometry']
  qt,qsz,qmodel=frame(qb);lt,lsz,lmodel=frame(lb);rt,rsz,rmodel=frame(rb)
  # The validated legacy depth adapter expects exactly 640x360 pair model dimensions, not arbitrary aspect.
  assert lmodel==rmodel==(640,360),(lmodel,rmodel)
  model=LoFTR(pretrained=None).eval().cpu();ck=torch.load(root/'models/loftr_indoor.ckpt',map_location='cpu',weights_only=True);model.load_state_dict(ck['state_dict'],strict=True)
  def pair(x,y):
   with torch.inference_mode():o=model({'image0':x,'image1':y})
   return tuple(o[k].cpu().numpy() for k in ('keypoints0','keypoints1','confidence'))
  la,ra,lc=pair(lt,rt)
  rows=dense_world(la,ra,lc,geo,*lmodel)
  confirmed=[]
  for X,luv,_ in rows:
   local=np.asarray(reg['R_world_to_camera'])@X+np.asarray(reg['t_world_to_camera']);uv,ok=camera_points_to_uv(local.reshape(1,3),reg)
   if ok[0] and np.linalg.norm(uv[0]*np.array(lmodel)-luv)*1280/lmodel[0]<=6:confirmed.append((X,luv))
  qa,lb2,qc=pair(qt,lt);good=qc>=.2;qa=qa[good];lb2=lb2[good]
  joined=[]
  if confirmed and len(lb2):
   arr=np.array([r[1] for r in confirmed]);dist=np.linalg.norm(arr[:,None,:]-lb2[None,:,:],axis=2);near=dist.argmin(1);rev=dist.argmin(0)
   for i,j in enumerate(near):
    if rev[j]==i and dist[i,j]<=3:joined.append((confirmed[i][0],qa[j],float(dist[i,j])))
  unique={}
  for X,uv,d in sorted(joined,key=lambda r:r[2]):
   key=(int(uv[0]//12),int(uv[1]//12))
   if key not in unique:unique[key]=(X,uv,d)
  joined=list(unique.values());w,h=qsz;xx=np.array([r[0] for r in joined]);yy=np.array([r[1] for r in joined])*np.array([w/qmodel[0],h/qmodel[1]]) if joined else np.empty((0,2))
  hold=np.array([block_hold(*r[1]) for r in joined],bool);tr=~hold
  result={'jobId':m['jobId'],'sourceId':q['sourceId'],'querySha256':q['frame']['sha256'],'queryObservedAt':q['frame']['observedAt'],'bridgeSourceId':bridge,'bridgeFrameSha256':r['frame']['sha256'],'bridgeGeneration':r['authority']['registrationGeneration'],'bridgeRegistrationSha256':sha(regbytes),'mapFrameSha256':m['mapFrameSha256'],'depthSha256':dm['depthSha256'],'referenceSha256':dm['referenceSha256'],'referenceView':dm['scanView'],'depthValidation':dm['depthValidation'],'bridgeToMeasuredDense':len(la),'bridgeDepthCandidates':len(rows),'bridgeMapProjectionConfirmed':len(confirmed),'queryToBridgeDense':len(qa),'unique3DLandmarks':len(joined),'trainCount':int(tr.sum()),'holdoutCount':int(hold.sum()),'method':'three-view feature transitivity: exact validated measured depth reprojects into independently registered bridge camera within 6 native px; reciprocal <=3px bridge join; disjoint query holdouts','state':'insufficient-geometry','worldGeometryEligible':False}
  if len(joined)>=18 and tr.sum()>=12 and hold.sum()>=6:
   c=fit(xx[tr],yy[tr],w,h)
   if c:
    _,v=c;train=validate(v,xx[tr],yy[tr],w,h);held=validate(v,xx[hold],yy[hold],w,h)
    ok=train['inliers']>=18 and train['cells']>=4 and held['inliers']>=6 and held['cells']>=3 and held['inliers']/held['total']>=.15 and train['median']<6 and held['median']<6 and held['p90']<14
    result.update(train=train,heldout=held,hypothesis={'rvec':v[:3].tolist(),'tvec':v[3:6].tolist(),'focalPx':float(v[6]),'radialK1':float(v[7]),'width':w,'height':h,'independentGeometryVerified':bool(ok)},state='candidate-await-distinct-current-witness' if ok else 'insufficient-geometry')
 result['seconds']=time.monotonic()-start;out=Path(out);out.write_text(json.dumps(result,allow_nan=False));out.chmod(0o600);print(json.dumps(result,allow_nan=False))
if __name__=='__main__':main()

