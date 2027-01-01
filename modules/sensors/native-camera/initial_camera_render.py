"""CPU bounded room mesh render, explicit coverage and held-out comparison.
No scene completion; missing/unmodeled pixels are dropped, never filled or scored.
"""
import os,time,json,hashlib
os.environ["OMP_NUM_THREADS"]="1";os.environ["OPENBLAS_NUM_THREADS"]="1"
from pathlib import Path
import numpy as np,cv2
cv2.setNumThreads(1)
def load_room_mesh(state):
 base=Path(state)/"calibration"
 data=json.loads((base/"dense-room-with-walkthrough.json").read_text());maptr=json.loads((base/"reference-display-transform.json").read_text())
 B=np.array(maptr["basis"]);center=np.array(maptr["center"])
 # Existing display transform: (world-center) @ B. Use inverse, not guessed registration.
 vertices=np.asarray(data["vertices"],np.float64)@B.T+center
 cols=np.asarray(data["vertexColors"],np.float32)
 faces=np.asarray(data["faces"],np.int32)
 return vertices,cols,faces,{"mesh":"dense-room-with-walkthrough.json","faceCount":len(faces),"vertexCount":len(vertices),"provisional":bool(data.get("provisional")),"geometry":data.get("method")}
def near_clip(v,c,zmin):
 points=[];colors=[]
 for i in range(len(v)):
  j=(i+1)%len(v);a,b=v[i],v[j];ca,cb=c[i],c[j];ina=a[2]>=zmin;inb=b[2]>=zmin
  if ina:points.append(a);colors.append(ca)
  if ina!=inb:
   x=(zmin-a[2])/(b[2]-a[2]);points.append(a+(b-a)*x);colors.append(ca+(cb-ca)*x)
 return np.array(points),np.array(colors)
def rasterize(vertices,colors,faces,rvec,tvec,focal,radial,width,height,*,output_width=320):
 ow=int(output_width);oh=round(height*ow/width);scale=ow/width
 R=cv2.Rodrigues(np.asarray(rvec,float))[0];cam=vertices@R.T+np.asarray(tvec,float);near=.035
 zbuf=np.full((oh,ow),np.inf,np.float32);rgb=np.zeros((oh,ow,3),np.float32)
 f=focal*scale;cx=ow/2;cy=oh/2;rendered=0
 def project(v):
  x=v[:,:2]/v[:,2,None];rr=np.sum(x*x,axis=1);x=x*(1+radial*rr)[:,None]
  return x*f+[cx,cy]
 for face in faces:
  v=cam[face];c=colors[face]
  if not np.isfinite(v).all() or np.max(v[:,2])<near:continue
  if np.min(v[:,2])<near:v,c=near_clip(v,c,near)
  if len(v)<3:continue
  for j in range(1,len(v)-1):
   vv=v[[0,j,j+1]];cc=c[[0,j,j+1]];uv=project(vv)
   if not np.isfinite(uv).all():continue
   x0=max(0,int(np.floor(np.min(uv[:,0]))));x1=min(ow-1,int(np.ceil(np.max(uv[:,0]))))
   y0=max(0,int(np.floor(np.min(uv[:,1]))));y1=min(oh-1,int(np.ceil(np.max(uv[:,1]))))
   if x1<x0 or y1<y0:continue
   a,b,c0=uv;den=(b[1]-c0[1])*(a[0]-c0[0])+(c0[0]-b[0])*(a[1]-c0[1])
   if abs(den)<1e-7:continue
   yy,xx=np.mgrid[y0:y1+1,x0:x1+1];xx=xx+.5;yy=yy+.5
   l0=((b[1]-c0[1])*(xx-c0[0])+(c0[0]-b[0])*(yy-c0[1]))/den
   l1=((c0[1]-a[1])*(xx-c0[0])+(a[0]-c0[0])*(yy-c0[1]))/den;l2=1-l0-l1
   inside=(l0>=0)&(l1>=0)&(l2>=0)
   if not inside.any():continue
   invz=l0/vv[0,2]+l1/vv[1,2]+l2/vv[2,2]
   zz=1/np.maximum(invz,1e-9);region=zbuf[y0:y1+1,x0:x1+1];win=inside&(zz<region)
   if not win.any():continue
   interpol=(l0[...,None]*cc[0]/vv[0,2]+l1[...,None]*cc[1]/vv[1,2]+l2[...,None]*cc[2]/vv[2,2])*zz[...,None]
   region[win]=zz[win];rgb[y0:y1+1,x0:x1+1][win]=interpol[win];rendered+=1
 valid=np.isfinite(zbuf)
 return np.clip(rgb,0,255).astype(np.uint8),zbuf,valid,{"renderedTrianglePieces":rendered,"coveredPixels":int(valid.sum()),"fullRasterPixels":ow*oh,"coverageFraction":float(valid.mean()),"renderMethod":"CPU z-buffer triangulated actual provisional room mesh, per-vertex color interpolation; radial vertex distortion approximate, holes not filled"}
def compare(render,mask,actual,*,tiles=8):
 # Local illumination robustness: independent luminance gradient direction comparison.
 h,w=mask.shape;src=cv2.resize(actual,(w,h),interpolation=cv2.INTER_AREA)
 src=cv2.cvtColor(src,cv2.COLOR_BGR2GRAY).astype(np.float32)/255
 dst=cv2.cvtColor(render,cv2.COLOR_RGB2GRAY).astype(np.float32)/255
 cov=cv2.erode(mask.astype(np.uint8),np.ones((5,5),np.uint8)).astype(bool)
 def grad(a):
  a=cv2.GaussianBlur(a,(5,5),0);dx=cv2.Sobel(a,cv2.CV_32F,1,0);dy=cv2.Sobel(a,cv2.CV_32F,0,1)
  return dx,dy,np.hypot(dx,dy)
 x,y,gm=grad(src);a,b,hm=grad(dst);valid=cov&(gm>.04)&(hm>.04)
 angle=np.abs((x*a+y*b)/np.maximum(1e-6,gm*hm))
 scores=[];covered=0
 for iy in range(4):
  for ix in range(tiles):
   ys=slice(iy*h//4,(iy+1)*h//4);xs=slice(ix*w//tiles,(ix+1)*w//tiles);q=valid[ys,xs]
   n=int(q.sum())
   if n<8:continue
   covered+=1;scores.append({"tile":[ix,iy],"support":n,"orientationAgreement":float(np.median(angle[ys,xs][q]))})
 return {"comparableCoveredPixels":int(cov.sum()),"matchedGradientPixels":int(valid.sum()),"coveredTiles":covered,"medianAbsoluteGradientOrientationAgreement":float(np.median(angle[valid])) if valid.any() else None,"tileEvidence":scores,"limitations":"No texture completion, incompletely modeled/cropped areas omitted. Gradient score alone cannot establish calibration."}
def selftest():
 v=np.array([[-1,-1,3],[1,-1,3],[-1,1,3],[1,1,3],[-.3,-.3,2],[.3,-.3,2],[0,.3,2]],float)
 c=np.array([[30,60,90]]*4+[[255,0,0]]*3,float);faces=np.array([[0,1,2],[1,3,2],[4,5,6]])
 rgb,z,mask,stats=rasterize(v,c,faces,[0,0,0],[0,0,0],80,0,160,90,output_width=160)
 assert stats["coveredPixels"]>0 and 0<stats["coverageFraction"]<1 and z[45,80]<2.1 and rgb[45,80,0]>200
 print("PASS CPU z-buffer measured geometry occlusion and explicit uncovered pixel mask")
if __name__=="__main__":selftest()
