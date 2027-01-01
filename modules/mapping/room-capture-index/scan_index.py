"""Index native media with stream timestamps. Selection works on previews; exported views retain original pixels."""
from pathlib import Path
import json,hashlib,os,sys,time,collections,math
import cv2,av,numpy as np
cv2.setNumThreads(1)
P=Path(__file__).resolve().parent
def digest(x):return hashlib.sha256(x).hexdigest()
def camera_pts(f):return float(f.pts*f.time_base)
def detail(g):
 # Normalized sharpness penalizes flat, clipped and dark samples.
 grad=cv2.Laplacian(g,cv2.CV_32F,ksize=3)
 tex=float(np.mean(np.minimum(grad*grad,4096)))
 mid=float(np.mean((g>12)&(g<242)))
 return tex*mid
def difference(prev,g):
 if prev is None:return None
 pts=cv2.goodFeaturesToTrack(prev,200,.012,8)
 if pts is None or len(pts)<12:return None
 new,ok,cost=cv2.calcOpticalFlowPyrLK(prev,g,pts,None,winSize=(19,19),maxLevel=3)
 idx=(ok.flatten()>0)&(cost.ravel()<25.)
 if idx.sum()<10:return None
 return float(np.median(np.linalg.norm((new-pts)[idx,:,0:2].reshape(-1,2),axis=1))/g.shape[1])
def meta(feed):
 s=feed.streams.video[0];c=s.codec_context
 return dict(width=c.width,height=c.height,codec=c.name,averageStreamFps=float(s.average_rate or 0),reportedBps=c.bit_rate,
      audio=[x.codec_context.name for x in feed.streams.audio],timeBase=[s.time_base.numerator,s.time_base.denominator])
def inventory(path,session):
 entries=[]
 if session:
    assert session['phase'] in ['saved','interrupted'] and session['bytes']==path.stat().st_size
    with path.open('rb') as f:
      for i,line in enumerate((path.parent/'timeline.jsonl').read_bytes().splitlines()):
        q=json.loads(line);m=q['record']
        assert m['id']==session['id'] and m['seq']==i and q['offset']==f.tell()
        assert digest(f.read(q['length']))==q['sha256']
        entries.append(m)
      assert f.tell()==session['bytes'] and len(entries)==session['next']
 events=[ev for m in entries for ev in m['events']]
 info=next((r[2] for r in events if r[0]=='open'),{})
 return dict(sourceBytes=path.stat().st_size,packetRecords=len(entries),events=dict(collections.Counter(q[0] for q in events)),
  sourceQuality=info.get('quality'),cameraPose=None,exposureVerified=False,complete=bool(entries and entries[-1].get('end') and session['phase']=='saved'))
def index(path,out,session=None,start=None,end=None,export=False):
 out.mkdir(exist_ok=True,parents=True)
 proof=inventory(path,session);chosen=[];samples=[];frameTimes=[]
 with av.open(str(path),options={'protocol_whitelist':'file'}) as feed:
   proof.update(meta(feed))
   s=feed.streams.video[0];s.codec_context.thread_count=1
   if start is not None:feed.seek(int(start/float(s.time_base)),stream=s)
   pool=[];prev=None;nextTime=-1;bucket=None
   def commit():
    nonlocal prev
    if not pool:return
    entry,g,image=max(pool,key=lambda z:z[0]['detail'])
    entry=entry.copy();flow=difference(prev,g);entry['medianShiftFraction']=flow
    if flow is not None and flow<.014 and prev is not None:return
    if entry['detail']<1:return
    if export:
       f=out/'frames'/('frame-%07d.jpg'%entry['index']);f.parent.mkdir(exist_ok=True)
       # Full decoded resolution, no crop. Never replace the original file.
       ok,b=cv2.imencode('.jpg',image.to_ndarray(format='bgr24'),[cv2.IMWRITE_JPEG_QUALITY,98]);assert ok
       f.write_bytes(b);entry.update(path='frames/'+f.name,imageSha=digest(b))
    chosen.append(entry);prev=g
   for f in feed.decode(s):
     if f.pts is None:continue
     t=camera_pts(f)
     if start is not None and t<start:continue
     if end is not None and t>=end:break
     frameTimes.append(t)
     if t+1.e-6<nextTime:continue
     nextTime=t+.119
     b=math.floor(t*2)
     if b!=bucket:commit();pool=[];bucket=b
     g=f.reformat(width=480,height=round(480*f.height/f.width),format='gray').to_ndarray()
     record=dict(index=len(frameTimes)-1,pts=f.pts,videoSeconds=t,detail=detail(g))
     samples.append(record);pool.append((record,g,f))
   commit()
 assert len(frameTimes)>1
 proof.update(firstPtsSeconds=frameTimes[0],lastPtsSeconds=frameTimes[-1],decodedFrames=len(frameTimes),
   measuredCadence=(len(frameTimes)-1)/(frameTimes[-1]-frameTimes[0]),rangeOnly=start is not None or end is not None,
   analyzed=len(samples),views=len(chosen),medianDetail=float(np.median([r['detail'] for r in samples])),
   selectedDetail=float(np.median([r['detail'] for r in chosen])) if chosen else None)
 if not proof['rangeOnly']:proof['containerBpsEstimate']=round(path.stat().st_size*8/(frameTimes[-1]-frameTimes[0]+1/proof['measuredCadence']))
 tmp=out/'selection.tmp';tmp.write_text(json.dumps(dict(summary=proof,keyframes=chosen),indent=2,allow_nan=False));os.replace(tmp,out/'selection.json')
 print(path.name,len(frameTimes),len(chosen),proof['width'],proof['height'],round(proof['measuredCadence'],2),round(proof['medianDetail'],1),round(proof['selectedDetail'] or 0,1),flush=True)
def run_session(folder):
 session=json.loads((folder/'session.json').read_bytes());assert session['video'] in ('video.mp4','video.webm')
 video=folder/session['video'];assert video.resolve().parent==folder.resolve() and not video.is_symlink()
 index(video,folder/'reconstruction',session,export=True)
if __name__=='__main__':
 if sys.argv[1]=='benchmark':
   index(Path(sys.argv[2]),P/'original',start=8.,end=14.,export=True)
 else:run_session(Path(sys.argv[1]))

