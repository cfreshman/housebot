"""Offline match of the exact generated phone calibration chirp against original
phone microphone audio. A match validates cue emission/capture, not distance."""
import json, sys
from pathlib import Path
import numpy as np
import av
from beacons import search,RATE
def run(folder):
    ev=[e for line in (folder/'timeline.jsonl').read_bytes().splitlines() for e in json.loads(line)['record']['events']]
    signal=next((e[2].get('sweep') for e in ev if e[0]=='signals'),None)
    if not signal:return {'status':'phone-chirps-disabled','scheduled':0,'uniqueMatches':0}
    start=next(e[2]['eventTime'] for e in ev if e[0]=='recorder-start')
    scheduled=[(e[1]-start)/1000 for e in ev if e[0]=='cue-playing']
    n=round(RATE*signal['seconds']);t=np.arange(n)/RATE
    a,b=signal['fromHz'],signal['toHz'];d=signal['seconds']
    ref=(signal['peak']*np.sin(np.pi*np.arange(n)/n)**2*np.sin(2*np.pi*(a*t+(b-a)*t*t/(2*d)))).astype('f')
    duration=2.4+d; windows=[np.zeros(round(RATE*duration),dtype='f') for _ in scheduled]
    video=json.loads((folder/'session.json').read_bytes())['video']
    if video not in ('video.mp4','video.webm'):raise ValueError('Unknown capture media')
    with av.open(str(folder/video),options={'protocol_whitelist':'file'}) as feed:
        if not feed.streams.audio:return {'status':'no-phone-microphone','scheduled':len(scheduled),'uniqueMatches':0}
        s=feed.streams.audio[0];resample=av.AudioResampler(format='fltp',layout='mono',rate=RATE)
        for pkt in feed.decode(s):
            for f in resample.resample(pkt):
                if f.pts is None:continue
                x=f.to_ndarray().ravel();clock=float(f.pts*f.time_base)
                for z,u in zip(windows,scheduled):
                    i=round((clock-u+1.2)*RATE);l=max(0,i);r=min(len(z),i+len(x))
                    if l<r:z[l:r]=x[l-i:r-i]
    result=[{'scheduledPhoneSeconds':u,'match':search(z,u-1.2,ref)} for z,u in zip(windows,scheduled)]
    out={'status':'matched-phone-cues','scheduled':len(scheduled),'uniqueMatches':sum(bool(r['match'] and r['match']['candidate']) for r in result),'physicalDistanceVerified':False,'source':'phone microphone recording, local chirp only','observations':result}
    path=folder/'reconstruction'/'phone-chirp-check.json';tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(out,indent=2,allow_nan=False));tmp.replace(path)
    print(json.dumps({k:v for k,v in out.items() if k!='observations'}))
    return out
if __name__=='__main__':run(Path(sys.argv[1]))
