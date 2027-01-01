import sys,time,json,hashlib,zipfile,os,math
from pathlib import Path
from itertools import combinations
from learned_pair import fit,validate,block_hold,LoFTR,torch,cv2,np
from learned_normal_light_pair import frame
from overlap_camera_lens import pixel_to_tangent,camera_points_to_uv
def sha(b):return hashlib.sha256(b).hexdigest()
def geometry(reg,uv):
 xy,valid=pixel_to_tangent(np.asarray(uv).reshape(-1,2),reg)
 R=np.asarray(reg['R_world_to_camera'],float);t=np.asarray(reg['t_world_to_camera'],float)
 C=-R.T@t;d=np.c_[xy,np.ones(len(xy))]@R;d/=np.linalg.norm(d,axis=1)[:,None]
 return C,d,valid
def tri(p,q):
 # p/q=(center, world ray, uv, reg, native model dims)
 C=np.asarray([p[0],q[0]]);D=np.asarray([p[1],q[1]])
 angle=np.degrees(np.arccos(np.clip(abs(D[0]@D[1]),0,1)))
 if angle<4:return None
 A=np.eye(3)[None,:,:]-D[:,:,None]*D[:,None,:];X=np.linalg.solve(A.sum(0),np.einsum('nij,nj->i',A,C))
 if np.min(np.sum((X-C)*D,axis=1))<=0:return None
 err=[]
 for C,d,uv,r,sz in (p,q):
  loc=np.asarray(r['R_world_to_camera'])@X+np.asarray(r['t_world_to_camera'])
  pred,ok=camera_points_to_uv(loc.reshape(1,3),r)
  if not ok[0]:return None
  err.append(float(np.linalg.norm((pred[0]-uv)*sz)))
 if max(err)>4:return None
 return X,err,angle
def main():
 start=time.monotonic();root=Path(__file__).parent;job=Path(sys.argv[1]);out=Path(sys.argv[2]);rows=[];pairs={};refs={}
 with zipfile.ZipFile(job) as z:
  m=json.loads(z.read('manifest.json'))
  for k,v in m['files'].items():assert sha(z.read(k))==v
  q=m['query'];qb=z.read(q['image']);assert sha(qb)==q['frame']['sha256']
  qt,qsz,qmodel=frame(qb);w,h=qsz;model=LoFTR(pretrained=None).eval().cpu();ck=torch.load(root/'models/loftr_indoor.ckpt',map_location='cpu',weights_only=True);model.load_state_dict(ck['state_dict'],strict=True)
  for r in m['references']:
   s=r['sourceId'];rb=z.read(r['image']);regbytes=z.read(r['registration']);reg=json.loads(regbytes.decode('utf-8-sig'));authority=r['authority']
   assert authority['validCameraGeometry'] and authority['state']=='registered' and sha(rb)==r['frame']['sha256']==authority['frameSha256'] and sha(regbytes)==authority['registrationSha256'] and reg['lensCalibration']['validated']
   rt,rsz,rmodel=frame(rb)
   with torch.inference_mode():o=model({'image0':qt,'image1':rt})
   a=o['keypoints0'].cpu().numpy();b=o['keypoints1'].cpu().numpy();c=o['confidence'].cpu().numpy()
   uv=b/np.array(rmodel);C,D,valid=geometry(reg,uv);valid&=c>=.2
   pairs[s]={'denseMatches':len(a),'validLensAndConfidence':int(valid.sum())}
   refs[s]=[(a[i],float(c[i]),(C,D[i],uv[i],reg,np.array(rmodel))) for i in np.where(valid)[0]]
  track_stats={}
  for s,t in combinations(refs,2):
   L=refs[s];R=refs[t];stats={'queryNear':0,'verifiedGeometry':0};track_stats[s+'|'+t]=stats
   if not L or not R:continue
   a=np.array([x[0] for x in L]);b=np.array([x[0] for x in R]);dist=np.linalg.norm(a[:,None,:]-b[None,:,:],axis=2);near=dist.argmin(1);rev=dist.argmin(0)
   for i,j in enumerate(near):
    if rev[j]!=i or dist[i,j]>3:continue
    stats['queryNear']+=1
    solution=tri(L[i][2],R[j][2])
    if solution is None:continue
    X,errs,ang=solution;stats['verifiedGeometry']+=1
    uv=(a[i]+b[j])*.5;rows.append((X,uv, min(L[i][1],R[j][1]),errs,ang))
  # Unique query blocks prevent spatially adjacent feature duplicates leaking across heldouts.
  unique={}
  for X,uv,c,errs,ang in sorted(rows,key=lambda x:sum(x[3])):
   key=(int(uv[0]//12),int(uv[1]//12))
   if key not in unique:unique[key]=(X,uv,c,errs,ang)
  rows=list(unique.values());xx=np.array([r[0] for r in rows]);yy=np.array([r[1] for r in rows])*np.array([w/qmodel[0],h/qmodel[1]]) if rows else np.empty((0,2))
  hold=np.array([block_hold(*r[1]) for r in rows],bool);tr=~hold
  result={'jobId':m['jobId'],'sourceId':q['sourceId'],'querySha256':q['frame']['sha256'],'queryObservedAt':q['frame']['observedAt'],'referenceFrames':{r['sourceId']:{'sha256':r['frame']['sha256'],'generation':r['authority']['registrationGeneration'],'observedAt':r['frame']['observedAt']} for r in m['references']},'mapFrameSha256':m['mapFrameSha256'],'pairs':pairs,'tracks':track_stats,'uniqueTriangulated':len(rows),'trainCount':int(tr.sum()),'holdoutCount':int(hold.sum()),'method':'current witnessed multi-view static candidate triangulation; reciprocal 3px query association, >4deg ray angle, <4px known-reference reprojection; disjoint query blocks','state':'insufficient-geometry','worldGeometryEligible':False}
  if len(rows)>=18 and tr.sum()>=12 and hold.sum()>=6:
   candidate=fit(xx[tr],yy[tr],w,h)
   if candidate:
    _,v=candidate;train=validate(v,xx[tr],yy[tr],w,h);held=validate(v,xx[hold],yy[hold],w,h)
    ok=train['inliers']>=18 and train['cells']>=4 and held['inliers']>=6 and held['cells']>=3 and held['inliers']/held['total']>=.15 and train['median']<6 and held['median']<6 and held['p90']<14
    result.update(train=train,heldout=held,hypothesis={'rvec':v[:3].tolist(),'tvec':v[3:6].tolist(),'focalPx':float(v[6]),'radialK1':float(v[7]),'width':w,'height':h,'independentGeometryVerified':bool(ok)},state='candidate-await-distinct-pair-and-current-witness' if ok else 'insufficient-geometry')
 result['seconds']=time.monotonic()-start;out.write_text(json.dumps(result,allow_nan=False));out.chmod(0o600);print(json.dumps(result,allow_nan=False))
if __name__=='__main__':main()

