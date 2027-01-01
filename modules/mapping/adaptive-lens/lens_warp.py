"""Same-mount optical correspondence calibration. No hardware or file writes.
Maps alternate native normalized pixels into a validated broad camera image.
"""
import numpy as np,cv2,hashlib
cv2.setNumThreads(1);cv2.setRNGSeed(20261228)
def basis(x):
 x=np.asarray(x,float)*2-1;u=x[:,0];v=x[:,1];return np.column_stack((np.ones(len(x)),u,v,u*u,u*v,v*v,u*u*u,u*u*v,u*v*v,v*v*v))
def apply(coeff,points):return (basis(points)@np.asarray(coeff)+1)/2
def coeff(x,y):return np.linalg.lstsq(basis(x),np.asarray(y)*2-1,rcond=None)[0]
def errors(a,b):return np.linalg.norm((a-b)*np.array([1920,1080]),axis=1)
def fit_pairs(alt,broad,seed=20261228,anchor=None):
 alt=np.asarray(alt,float);broad=np.asarray(broad,float);n=len(alt)
 if n<60:return {'valid':False,'reason':'insufficient distinct pairs','pairs':n}
 # Split spatially distributed deterministic unique correspondences before model fit.
 key=(np.rint(alt[:,0]*10000).astype('int64')*73856093)^(np.rint(alt[:,1]*10000).astype('int64')*19349663);test=np.flatnonzero(key%5==0);train=np.flatnonzero(key%5!=0)
 if len(test)<15:return {'valid':False,'reason':'insufficient independent heldout','pairs':n}
 rng=np.random.default_rng(seed);best=None
 for _ in range(1300):
  ix=rng.choice(train,14,replace=False);A=basis(alt[ix]);
  if np.linalg.cond(A)>1e4:continue
  c=coeff(alt[ix],broad[ix]);e=errors(apply(c,alt[train]),broad[train]);good=train[e<10];score=(len(good),-float(np.median(e[e<10])) if len(good) else -1e9)
  if best is None or score>best[0]:best=(score,good)
 if best is None or len(best[1])<40:return {'valid':False,'reason':'robust fit support insufficient','pairs':n}
 support=best[1]
 for _ in range(3):
  f=coeff(alt[support],broad[support]);e=errors(apply(f,alt[train]),broad[train]);support=train[e<8]
  if len(support)<40:return {'valid':False,'reason':'refined support insufficient','pairs':n}
 f=coeff(alt[support],broad[support]);inv=coeff(broad[support],alt[support]);F=errors(apply(f,alt[test]),broad[test]);I=errors(apply(inv,broad[test]),alt[test]);good=(F<12)&(I<12);hold=test[good]
 def quality(v):return {'median':float(np.median(v)) if len(v) else 999.,'p90':float(np.percentile(v,90)) if len(v) else 999.}
 def cells(x):return len(set(tuple(np.minimum(3,np.maximum(0,(p*4).astype(int)))) for p in x))
 hull=cv2.convexHull(alt[support].astype('float32')); validBounds=None
 for pad in np.linspace(.02,.28,27):
  corners=[(float(pad),float(pad)),(float(1-pad),float(pad)),(float(pad),float(1-pad)),(float(1-pad),float(1-pad))]
  if all(cv2.pointPolygonTest(hull,c,False)>=0 for c in corners):validBounds=[float(pad),float(pad),float(1-pad),float(1-pad)];break
 if validBounds is None:return {'valid':False,'reason':'no supported rectangular optical domain','pairs':n}
 lo,_,hi,_=validBounds;grid=np.array([(x,y) for y in np.linspace(lo,hi,21) for x in np.linspace(lo,hi,21)]);warp=apply(f,grid);roundtrip=errors(apply(inv,warp),grid);eps=.0001;dx=(apply(f,grid+[eps,0])-warp)/eps;dy=(apply(f,grid+[0,eps])-warp)/eps;det=dx[:,0]*dy[:,1]-dx[:,1]*dy[:,0]
 hull=cv2.convexHull(alt[support].astype('float32'));area=float(cv2.contourArea(hull));coverage=float(np.mean(np.all((warp>=-.01)&(warp<=1.01),axis=1)));qF=quality(F[good]);qI=quality(I[good]);qR=quality(roundtrip)
 valid=bool(len(hold)>=20 and len(hold)/len(test)>=.45 and cells(alt[hold])>=8 and cells(alt[support])>=12 and area>=.55 and qF['median']<=4 and qF['p90']<=9 and qI['median']<=4 and qI['p90']<=9 and qR['p90']<=8 and min(det)>0 and coverage>=.99)
 angular=None
 if anchor and len(hold):
  def rays(points):
   f0,k,s,cx,cy=[float(anchor[k]) for k in ('f','k','stretch','cx','cy')];v=(points*np.array([1920,1080])-[cx,cy])/f0;v[:,0]*=1-s*np.minimum((v[:,0]*f0/960)**2,1);r=np.linalg.norm(v,axis=1);th=r.copy()
   for _ in range(8):th-=(th+k*th**3-r)/(1+3*k*th**2)
   out=np.column_stack((v*(np.tan(np.clip(th,0,1.52))/np.maximum(r,1e-8))[:,None],np.ones(len(v))));return out/np.linalg.norm(out,axis=1)[:,None]
  A=rays(apply(f,alt[hold]));B=rays(broad[hold]);angular=float(np.median(np.degrees(np.arccos(np.clip(np.sum(A*B,axis=1),-1,1)))))
 anchorBounds=[float(warp[:,0].min()),float(warp[:,1].min()),float(warp[:,0].max()),float(warp[:,1].max())]
 terms=['1','x','y','x2','xy','y2','x3','x2y','xy2','y3'];lensModel={'kind':'anchor-polynomial-v1','altToAnchor':{'coefficients':f.tolist(),'terms':terms},'anchorToAlt':{'coefficients':inv.tolist(),'terms':terms},'coordinateConvention':'centered-normalized (x=2u-1,y=2v-1)','validAltBounds':validBounds,'validAnchorBounds':anchorBounds,'heldoutMedianPx':max(qF['median'],qI['median']),'heldoutP90Px':max(qF['p90'],qI['p90']),'roundtripP90Px':qR['p90'],'heldoutAngularMedianDeg':angular,'coverageCells':cells(alt[hold]),'validated':valid}
 return {'lensModel':lensModel,'valid':valid,'model':'normalized-cubic-cross-lens-v1','pairs':n,'training':len(support),'heldout':len(hold),'heldoutTotal':len(test),'heldoutCells':cells(alt[hold]),'trainingCells':cells(alt[support]),'alternateSupportHullArea':area,'forwardNativePx':qF,'inverseNativePx':qI,'roundtripGridNativePx':qR,'minJacobian':float(min(det)),'mappedBroadCoverage':coverage,'altToBroad':f.tolist(),'broadToAlt':inv.tolist(),'heldoutBeforeFit':True}
def match_images(alt_bytes,broad_bytes,anchor=None):
 a=cv2.imdecode(np.frombuffer(alt_bytes,np.uint8),0);b=cv2.imdecode(np.frombuffer(broad_bytes,np.uint8),0)
 if a is None or b is None:return {'valid':False,'reason':'image decode'}
 detector=cv2.SIFT_create(nfeatures=4000,contrastThreshold=.012);ka,da=detector.detectAndCompute(a,None);kb,db=detector.detectAndCompute(b,None)
 if da is None or db is None:return {'valid':False,'reason':'no features'}
 m=cv2.BFMatcher();fw=m.knnMatch(da,db,k=2);rv=m.knnMatch(db,da,k=2);reverse={x.queryIdx:x.trainIdx for x,y in rv if x.distance<.79*y.distance};pairs=[x for x,y in fw if x.distance<.79*y.distance and reverse.get(x.trainIdx)==x.queryIdx]
 alt=np.array([ka[x.queryIdx].pt for x in pairs])/np.array(a.shape[::-1]);broad=np.array([kb[x.trainIdx].pt for x in pairs])/np.array(b.shape[::-1]);q=fit_pairs(alt,broad,anchor=anchor);q.update(altFrameSha=hashlib.sha256(alt_bytes).hexdigest(),broadFrameSha=hashlib.sha256(broad_bytes).hexdigest());return q
if __name__=='__main__':
 rng=np.random.default_rng(8);a=rng.uniform(.01,.99,(600,2));x=a[:,0]-.5;y=a[:,1]-.5;b=np.column_stack((.5+.62*x+.08*x**3,.5+.62*y+.04*y**3));b+=rng.normal(0,.00035,b.shape);bad=rng.choice(len(a),100,replace=False);b[bad]=rng.random((len(bad),2));q=fit_pairs(a,b);assert q['valid'],q;print({k:v for k,v in q.items() if k not in ('altToBroad','broadToAlt')});assert not fit_pairs(a[:20],b[:20])['valid']; print('synthetic outlier + independent heldout + inverse roundtrip PASS')

