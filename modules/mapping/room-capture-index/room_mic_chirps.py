"""Find phone chirps in the retained owner raw microphone archive.
Only correlation observations leave memory; never export recorded PCM.
Receiver clocks are not acoustic exposure clocks, so no distance estimates."""
import datetime as dt,io,json,sys,wave
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
from beacons import search,RATE
H=Path(__file__).resolve().parents[2];sys.path.insert(0,str(H/'research/question-loop-stage'))
from microphone_registry import source_ids
from local_clip_broker import samples,make_audio
def timevalue(x):return dt.datetime.fromisoformat(x.replace('Z','+00:00')).timestamp()
def run(folder):
    events=[e for l in (folder/'timeline.jsonl').read_bytes().splitlines() for e in json.loads(l)['record']['events']]
    clocks=[(e[1],e[2]) for e in events if e[0]=='clock']
    if not clocks:return {'status':'no-clock-anchor'}
    _,c=min(clocks,key=lambda z:z[1]['t3']-z[1]['t0'])
    half=(c['t3']-c['t0'])*.5
    anchor=(c['boxIn']+c['boxOut'])/2-(c['t0']+c['t3'])/2
    cues=[(anchor+e[1])/1000 for e in events if e[0]=='cue-playing']
    sig=next((e[2].get('sweep') for e in events if e[0]=='signals'),None)
    if not sig or not cues:return {'status':'chirps-disabled'}
    n=round(RATE*sig['seconds']);t=np.arange(n)/RATE
    a,b=sig['fromHz'],sig['toHz'];d=sig['seconds']
    ref=(sig['peak']*np.sin(np.pi*np.arange(n)/n)**2*np.sin(2*np.pi*(a*t+(b-a)*t*t/(2*d)))).astype('f')
    sources=[s for s in source_ids(H/'state') if s not in ('pc-mic-echo-cancelled','pc-mic-postgain')]
    out=[]
    for mic in sources:
        findings=[];available=0
        # Read only the calibration cue intervals, rather than the surrounding archive.
        for cue in cues:
            lo=cue-.6;hi=cue+1.2
            rows=samples(H/'state',mic,lo,hi,'audio-window')
            if not rows:continue
            wav,cov=make_audio(rows,lo,hi,source=mic)
            if not wav or not cov.get('actualStartAt'):continue
            available+=1
            with wave.open(io.BytesIO(wav),'rb') as w:
                if w.getnchannels()!=1 or w.getsampwidth()!=2:continue
                from math import gcd
                rate=w.getframerate();g=gcd(rate,RATE);x=resample_poly(np.frombuffer(w.readframes(w.getnframes()),'<i2').astype('f')/32768,RATE//g,rate//g)
            q=search(x,timevalue(cov['actualStartAt'])-cue,ref)
            if q:findings.append(dict(cueUtc=cue,relativeReceiverSeconds=q['videoSeconds'],correlation=q['correlation'],candidate=q['candidate']))
        out.append(dict(microphone=mic,availableWindows=available,uniqueMatches=sum(x['candidate'] for x in findings),findings=findings))
        print(json.dumps({k:v for k,v in out[-1].items() if k!='findings'}),flush=True)
    result=dict(status='receiver-correlation',clockRoundTripHalfMs=half,cues=len(cues),sources=out,acousticDistanceVerified=False)
    p=folder/'reconstruction'/'room-mic-chirp-check.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(result,indent=2,allow_nan=False));tmp.replace(p)
    return result
if __name__=='__main__':run(Path(sys.argv[1]))
