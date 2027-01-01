"""One global candidate→incumbent Sim(3) in the existing map frame.
Correspondences are exact registered image names, blocked in acquisition order.
No piece-wise transforms, metric scale inference, or map promotion.
"""
import argparse,hashlib,json,struct,time
from pathlib import Path
import numpy as np

def images(path):
 out={}
 with (path/'images.bin').open('rb') as f:
  def rd(fmt):
   n=struct.calcsize('<'+fmt);b=f.read(n)
   if len(b)!=n:raise EOFError('truncated COLMAP images record')
   return struct.unpack('<'+fmt,b)
  for _ in range(rd('Q')[0]):
   i,*qtc=rd('i7di');q=np.asarray(qtc[:4]);t=np.asarray(qtc[4:7]);name=bytearray()
   while True:
    b=f.read(1)
    if b==b'\0':break
    if not b:raise EOFError('missing COLMAP image name')
    name.extend(b)
   w,x,y,z=q/np.linalg.norm(q)
   R=np.array([[1-2*(y*y+z*z),2*(x*y-w*z),2*(x*z+w*y)],[2*(x*y+w*z),1-2*(x*x+z*z),2*(y*z-w*x)],[2*(x*z-w*y),2*(y*z+w*x),1-2*(x*x+y*y)]])
   n=name.decode();assert n not in out
   out[n]=(i,R,-R.T@t)
   f.seek(24*rd('Q')[0],1)
  assert not f.read(1)
 return out

def sim3(x,y):
 mx=x.mean(0);my=y.mean(0);a=x-mx;b=y-my
 if np.linalg.matrix_rank(a)<2:raise ValueError('insufficient camera trajectory diversity')
 U,D,Vt=np.linalg.svd(b.T@a);S=np.diag([1,1,np.linalg.det(U@Vt)]);R=U@S@Vt;s=float(np.sum(D*np.diag(S))/np.sum(a*a));t=my-s*R@mx
 if not s>0:raise ValueError('nonpositive scale')
 return s,R,t

def err(model,x,y,rx,ry):
 s,R,t=model;center=np.linalg.norm(s*x@R.T+t-y,axis=1);delta=(rx@R.T)@np.swapaxes(ry,1,2);angle=np.degrees(np.arccos(np.clip((np.trace(delta,axis1=1,axis2=2)-1)/2,-1,1)))
 return center,angle

def measure(a,b):return {'n':len(a),'center_median_p95_max':np.quantile(a,[.5,.95,1]).tolist(),'rotation_deg_median_p95_max':np.quantile(b,[.5,.95,1]).tolist()}

def evaluate(incumbent,candidate):
 old=images(incumbent);new=images(candidate);names=sorted(set(old)&set(new),key=lambda n:old[n][0])
 if len(names)<8:return {'status':'insufficient-common-registered-views','common':len(names),'mapModified':False}
 x=np.stack([new[n][2] for n in names]);y=np.stack([old[n][2] for n in names]);rx=np.stack([new[n][1] for n in names]);ry=np.stack([old[n][1] for n in names])
 allfit=sim3(x,y);s,R,t=allfit;fold=[]
 for indices in np.array_split(np.arange(len(x)),4):
  train=np.setdiff1d(np.arange(len(x)),indices);m=sim3(x[train],y[train]);a,b=err(m,x[indices],y[indices],rx[indices],ry[indices]);fold.append(measure(a,b))
 return {'status':'aligned-candidate-awaiting-independent-quality-comparison','method':'similarity fit from exact common original registered camera centers; four contiguous held-out incumbent image-ID groups','equation':'old_point = scale * rotation @ joint_point + translation','scale':s,'rotation':R.tolist(),'translation':t.tolist(),'all':measure(*err(allfit,x,y,rx,ry)),'blocked_holdouts':fold,'oldRegisteredViews':len(old),'candidateRegisteredViews':len(new),'metricScaleVerified':False,'mapModified':False,'units':'old COLMAP unscaled reconstruction units'}

def main():
 p=argparse.ArgumentParser();p.add_argument('incumbent',type=Path);p.add_argument('candidate',type=Path);p.add_argument('--out',type=Path);a=p.parse_args();r=evaluate(a.incumbent,a.candidate)
 if a.out:a.out.write_text(json.dumps(r,indent=2)+'\n')
 print(json.dumps({k:v for k,v in r.items() if k not in ('rotation','translation')},indent=2))
if __name__=='__main__':main()
