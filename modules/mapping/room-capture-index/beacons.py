"""Match the original quiet reference against captured microphone audio, without rendering it."""
import json,hashlib,wave
from pathlib import Path
import numpy as np
from scipy.signal import fftconvolve,resample_poly
import av
RATE=12000
def readref(reference,expected_sha256):
 if reference is None or not expected_sha256 or hashlib.sha256(reference.read_bytes()).hexdigest()!=expected_sha256:raise ValueError('reference identity unavailable or changed')
 with wave.open(str(reference),'rb') as w:
    assert w.getnchannels()==2 and w.getframerate()==48000
    data=np.frombuffer(w.readframes(w.getnframes()),'<i2').reshape(-1,2).mean(1)/32768.
 return resample_poly(data,1,4).astype(np.float32)
def search(x,a,ref):
 if len(x)<len(ref):return None
 ref=ref-np.mean(ref);rn=np.linalg.norm(ref)
 xx=np.r_[0.,np.cumsum(x.astype(float)**2)]
 norm=np.sqrt(np.maximum(xx[len(ref):]-xx[:-len(ref)],1e-10))*rn
 t=np.abs(fftconvolve(x,ref[::-1],mode='valid'))/norm
 k=int(t.argmax());scores=np.delete(t,np.arange(max(0,k-int(RATE*.03)),min(len(t),k+int(RATE*.03))))
 other=float(scores.max()) if len(scores) else 0.
 return dict(videoSeconds=float(a+k/RATE),correlation=float(t[k]),alternate=other,candidate=bool(t[k]>.12 and t[k]>other*1.35))
def measure(folder,video,reference,reference_hash=None):
 log=folder/'speaker-check.jsonl'
 if not log.is_file():return {'status':'no-speaker-check'}
 rows=[json.loads(l) for l in log.read_text().splitlines() if l]
 slots=[r for r in rows if r.get('origin')=='speaker-hub' and r.get('status')=='scheduled' and r.get('expectedArrivalUtcMs')]
 if not slots:return {'status':'no-scheduled-receipt'}
 events=[v for r in (folder/'timeline.jsonl').read_text().splitlines() for v in json.loads(r)['record']['events']]
 clocks=[(v[1],v[2]) for v in events if v[0]=='clock']
 onset=next((v for v in events if v[0]=='recorder-start'),None)
 if not onset or not clocks:return {'status':'no-clock-anchor'}
 mono,c=min(clocks,key=lambda z:z[1]['t3']-z[1]['t0'])
 t0=(c['boxIn']+c['boxOut'])/2+onset[1]-(c['t0']+c['t3'])/2
 spans=[(v,(v['expectedArrivalUtcMs']-t0)*.001) for v in slots]
 try:ref=readref(reference,reference_hash)
 except (OSError,ValueError,AssertionError,wave.Error):return {'status':'no-qualified-acoustic-reference'}
 with av.open(str(video),options={'protocol_whitelist':'file'}) as feed:
    if not feed.streams.audio:return {'status':'no-phone-mic'}
    stream=feed.streams.audio[0]
    resample=av.AudioResampler(format='fltp',layout='mono',rate=RATE)
    arrays=[np.zeros(round(RATE*(2.4+len(ref)/RATE)),np.float32) for _ in spans]
    origin=float(feed.streams.video[0].start_time or 0)*float(feed.streams.video[0].time_base)
    for pkt in feed.decode(stream):
      for f in resample.resample(pkt):
        if f.pts is None:continue
        x=f.to_ndarray().ravel();t=float(f.pts*f.time_base)-origin
        for z,(_,u) in zip(arrays,spans):
            i=round((t-u+1.2)*RATE);l=max(0,i);r=min(len(z),i+len(x))
            if l<r:z[l:r]=x[l-i:r-i]
 found=[]
 for z,(r,u) in zip(arrays,spans):
    found.append(dict(target=r['target'],scheduledSeconds=u,match=search(z,u-1.2,ref)))
 return dict(status='correlation-only',clockHalfRoundTripMs=(c['t3']-c['t0'])*.5,observations=found,
             synchronizedExposure=False,acousticDistanceMeasured=False)
if __name__=='__main__':
 import sys
 ref=readref(Path(sys.argv[1]),sys.argv[2])
 x=np.random.default_rng(7).normal(0,.004,4*RATE).astype('f')
 assert not search(x,0,ref)['candidate']
 x[RATE:RATE+len(ref)]+=ref*.6
 hit=search(x,0,ref);assert hit['candidate'] and abs(hit['videoSeconds']-1)<.002
 x[int(2.5*RATE):int(2.5*RATE)+len(ref)]+=ref*.6
 assert not search(x,0,ref)['candidate']
 print('generated offset, noise, duplicate checks passed',hit)

