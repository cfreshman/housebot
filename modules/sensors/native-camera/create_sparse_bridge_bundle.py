import sys,json,hashlib,zipfile,uuid,os
from pathlib import Path
P=Path(__file__).parent;R=P.parents[1];STATE=R/'state';base=STATE/'calibration/gecko-scan';exp=base/'retry-cross/exports/0'
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
 bank=Path(sys.argv[1]);current=Path(sys.argv[2]);bridge=sys.argv[3]
 with zipfile.ZipFile(bank) as z,zipfile.ZipFile(current) as c:
  m=json.loads(z.read('manifest.json'));cm=json.loads(c.read('manifest.json'));assert m['scanFrameTransformSha256']==cm['mapFrameSha256']
  ref={r['scanView']:r for r in m['references']};cam=next(r for r in cm['references'] if r['sourceId']==bridge)
  assert cam['authority']['validCameraGeometry']
  pts={};raw=(exp/'points3D.txt').read_bytes()
  for l in raw.decode().splitlines():
   if l.startswith('#') or not l:continue
   a=l.split();pid=int(a[0]);error=float(a[7]);n=(len(a)-8)//2
   if error<=3 and n>=3:pts[pid]=[float(x) for x in a[1:4]]+[error,n]
  cameras={}
  for l in (exp/'cameras.txt').read_text().splitlines():
   if l.startswith('#') or not l:continue
   a=l.split();cameras[int(a[0])]=[int(a[2]),int(a[3])]
  result={};images=(exp/'images.txt').read_bytes();ls=[l for l in images.decode().splitlines() if not l.startswith('#')]
  for i in range(0,len(ls)-1,2):
   if not ls[i]:continue
   a=ls[i].split();iid=int(a[0])
   if iid not in ref:continue
   w,h=cameras[int(a[8])];image=ls[i+1].split()
   # Verify exact original measured scan image SHA in existing immutable bank manifest.
   assert sha((base/'frames'/a[9]).read_bytes())==ref[iid]['sha256']
   obs=[]
   for j in range(0,len(image),3):
    pid=int(image[j+2])
    if pid in pts:obs.append([pid,float(image[j])/w,float(image[j+1])/h,*pts[pid]])
   result[str(iid)]={'sha256':ref[iid]['sha256'],'width':w,'height':h,'observations':obs}
  meta={'jobId':uuid.uuid4().hex,'currentJobId':cm['jobId'],'bridgeSourceId':bridge,'bridgeRegistrationSha256':cam['authority']['registrationSha256'],'parentBankJobId':m['jobId'],'mapFrameSha256':cm['mapFrameSha256'],'imagesSha256':sha(images),'points3DSha256':sha(raw),'references':result}
  data=json.dumps(meta,separators=(',',':'),allow_nan=False).encode();p=P/'offload-bundles'/f"{meta['jobId']}.zip"
  with zipfile.ZipFile(p,'w',compression=zipfile.ZIP_DEFLATED) as z:z.writestr('manifest.json',data)
  print(json.dumps({'jobId':meta['jobId'],'bundle':str(p),'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size,'views':len(result),'observations':sum(len(x['observations']) for x in result.values()),'uniqueMapPoints':len({q[0] for x in result.values() for q in x['observations']})}))
if __name__=='__main__':main()

