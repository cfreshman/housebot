"""Native COLMAP geometric depth output -> existing calibrated depth artifact format.
This is only file-format/calibration conversion; no depth estimation or map promotion.
"""
import argparse,hashlib,json,struct,subprocess,sys,time
from pathlib import Path
import cv2,numpy as np
from joint_incremental import sha,model_files,put
from joint_alignment import images
cv2.setNumThreads(1)
def camera_intrinsics(model):
 with (model/'cameras.bin').open('rb') as f:
  n=struct.unpack('<Q',f.read(8))[0];out={}
  for _ in range(n):
   i,kind,w,h=struct.unpack('<iiQQ',f.read(24))
   if kind==0:fx,cx,cy=struct.unpack('<3d',f.read(24));fy=fx
   elif kind==1:fx,fy,cx,cy=struct.unpack('<4d',f.read(32))
   else:raise ValueError('Native undistorted camera must be pinhole')
   out[i]=(w,h,np.array([[fx,0,cx],[0,fy,cy],[0,0,1.]]))
  assert not f.read(1)
 return out
def camera_ids(model):
 with (model/'images.bin').open('rb') as f:
  rd=lambda fmt:struct.unpack(fmt,f.read(struct.calcsize(fmt)))
  out={}
  for _ in range(rd('<Q')[0]):
   i,*qp,camera=rd('<i7di');name=bytearray()
   while True:
    b=f.read(1)
    if b==b'\0':break
    if not b:raise EOFError('COLMAP image name truncated')
    name.extend(b)
   out[name.decode()]=(i,camera)
   f.seek(24*rd('<Q')[0],1)
  assert not f.read(1)
 return out
def depth_file(p):
 # Official COLMAP mixed text/binary dense format; scalar float32 depth.
 with p.open('rb') as f:
  header=bytearray()
  while header.count(b'&')<3:
   b=f.read(1)
   if not b or len(header)>100:raise ValueError('Native depth header invalid')
   header.extend(b)
  w,h,c=map(int,header.decode().strip('&').split('&'));assert c==1 and w>0 and h>0
  a=np.fromfile(f,dtype='<f4');assert len(a)==w*h
 return a.reshape(h,w)
def main():
 p=argparse.ArgumentParser();p.add_argument('--workspace',type=Path,required=True);p.add_argument('--source-model',type=Path,required=True);p.add_argument('--job',type=Path,required=True);p.add_argument('--depth-records',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 job=json.loads(a.job.read_text());record=json.loads(a.depth_records.read_text());assert record['phase']=='complete';ws=a.workspace.resolve();model=ws/'sparse';orig=images(a.source_model);poses=images(model);camids=camera_ids(model);K=camera_intrinsics(model)
 assert all(name in orig and orig[name][0]==v[0] and np.allclose(orig[name][1],v[1],atol=1e-8) and np.allclose(orig[name][2],v[2],atol=1e-8) for name,v in poses.items())
 source={q['name']:q for q in job['imageEvidence']};a.out.mkdir(exist_ok=False,parents=True);rows=[];valid_total=0
 for q in record.get('nativeDepthMaps',record.get('depthMaps',[])):
  path=q['name']
  if 'nativeDepthMaps' in record:
   f=(ws/path).resolve();assert f.is_relative_to(ws/'stereo/depth_maps')
   name=str(f.relative_to(ws/'stereo/depth_maps')).replace('\\','/')[:-len('.geometric.bin')]
  else:
   name=path[:-len('.geometric.bin')];f=ws/'stereo/depth_maps'/path
  assert name in poses and name in source and source[name]['role']=='train' and sha(f)==q['sha256']
  d=depth_file(f);valid=np.isfinite(d)&(d>0);h,w=d.shape;i,cam=camids[name];cw,ch,k=K[cam];k=k.copy();k[0]*=w/cw;k[1]*=h/ch
  pose=poses[name];R=pose[1];t=-R@pose[2];im=ws/'images'/name;rgb=cv2.imread(str(im),cv2.IMREAD_COLOR);assert rgb is not None and rgb.shape[:2]==(ch,cw)
  if (h,w)!=(ch,cw):rgb=cv2.resize(rgb,(w,h),interpolation=cv2.INTER_AREA)
  rgb=cv2.cvtColor(rgb,cv2.COLOR_BGR2RGB);fout=a.out/f'view-{i}.npz';np.savez_compressed(fout,depth=np.where(valid,d,0).astype(np.float32),valid=valid,K=k,R=R,t=t,rgb=rgb,source_sha256=source[name]['sha256'])
  rows.append({'image_id':i,'sourceImageName':name,'file':fout.name,'sha256':sha(fout),'sourceSha256':source[name]['sha256'],'nativeDepthSha256':sha(f),'undistortedImageSha256':sha(im),'valid_pixel_count':int(valid.sum()),'total_pixel_count':int(valid.size)})
  valid_total+=int(valid.sum())
 assert rows and valid_total>0
 put(a.out/'plane-sweep-receipt.json',{'scope':'Official COLMAP native geometrically consistent filtered depth (not a new estimator). Converted calibrated depth/RGB, unscaled candidate map frame. No map promotion.','candidateFrameSha256':job['identity']['candidateFrameSha256'],'nativeDepthRecordSha256':sha(a.depth_records),'sourceSparseSha256':model_files(a.source_model),'undistortedSparseSha256':model_files(model),'sourceJobId':job['jobId'],'reference_views':len(rows),'validPixels':valid_total,'viewrows':rows,'captureTime':None,'mapModified':False})
 print(json.dumps({'views':len(rows),'validPixels':valid_total,'receipt':str(a.out/'plane-sweep-receipt.json')}))
if __name__=='__main__':main()
