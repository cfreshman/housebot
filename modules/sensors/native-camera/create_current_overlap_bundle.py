import sys,time,json,hashlib,zipfile,uuid,re
from pathlib import Path
from datetime import datetime,timezone
P=Path(__file__).parent;ROOT=P.parents[1];STATE=ROOT/'state'
sys.path.insert(0,str(ROOT/'research/question-loop-stage'))
from external_camera_ring import frames
from local_clip_broker import live_samples
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
 for _ in range(5):
  try:return json.loads(p.read_text(encoding='utf-8-sig'))
  except (OSError,ValueError):time.sleep(.03)
 return {}
def capture(s,desired=None):
 now=time.time()
 if (STATE/'local-camera-sensors'/f'{s}.json').exists():
  rows=frames(s,now-3,now+.25)
  for _,m,b in reversed(rows):
   if (not desired or m['sha256']==desired) and sha(b)==m['sha256']:return m,b
 else:
  if desired:
   for _,m,b in reversed(live_samples(STATE,s,now-4,now+.25,'video-frame')):
    if sha(b)==desired and m.get('sha256')==desired:return m,b
  p=STATE/'segmentation-input'/f'{s}.json'
  try:
   m=read(p);b=p.with_suffix('.jpg').read_bytes()
   if m==read(p) and sha(b)==m['sha256'] and (not desired or desired==m['sha256']):return m,b
  except (ValueError,OSError,KeyError):pass
def main():
 q=sys.argv[1]
 assert re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',q)
 a=read(STATE/'camera-calibration-status.json');refs={};files={}
 tr=(STATE/'calibration/reference-display-transform.json').read_bytes();files['transform.json']=tr
 started=time.monotonic()
 for _ in range(16):
  a=read(STATE/'camera-calibration-status.json')
  for s,r in a['sources'].items():
   if s==q or s in refs or not r.get('validCameraGeometry') or r.get('state')!='registered':continue
   p=STATE/'calibration'/f'{s}-registration.json';rb=p.read_bytes()
   if sha(rb)!=r.get('registrationSha256'):continue
   f=capture(s,r['frameSha256'])
   if not f:continue
   m,b=f
   if abs(datetime.fromisoformat(m['observedAt']).timestamp()-datetime.fromisoformat(r['observedAt']).timestamp())>.001:continue
   refs[s]={'sourceId':s,'frame':m,'authority':r,'image':f'{s}.jpg','registration':f'{s}.json'}
   files[f'{s}.jpg']=b;files[f'{s}.json']=rb
  if len(refs)>=3:break
  time.sleep(.15)
 qr=capture(q);assert qr and len(refs)>=2,(len(refs),'insufficient exact current witnessed references')
 m,b=qr;files['query.jpg']=b
 mnow=datetime.now(timezone.utc).isoformat();job=uuid.uuid4().hex
 manifest={'jobId':job,'createdAt':mnow,'query':{'sourceId':q,'frame':m,'image':'query.jpg'},'references':list(refs.values()),'files':{k:sha(v) for k,v in files.items()},'mapFrameSha256':sha(tr)}
 out=P/'offload-bundles'/f'{job}.zip'
 with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_STORED) as z:
  for k,v in files.items():z.writestr(k,v)
  z.writestr('manifest.json',json.dumps(manifest,separators=(',',':'),allow_nan=False))
 print(json.dumps({'state':'ready','jobId':job,'bundle':str(out),'bytes':out.stat().st_size,'sha256':sha(out.read_bytes()),'query':m['sha256'],'refs':{s:{'sha256':r['frame']['sha256'],'observedAt':r['frame']['observedAt'],'generation':r['authority']['registrationGeneration']} for s,r in refs.items()},'seconds':time.monotonic()-started}))
if __name__=='__main__':main()

