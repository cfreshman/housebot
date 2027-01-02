import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"modules/world/question-loop"))
import numpy as np, json
from scipy.signal import butter,sosfilt
from acoustic_localization import analyze_observations
fs=16000;n=16000
rng=np.random.default_rng(42)
wave=sosfilt(butter(4,[500,3800],btype='band',fs=fs,output='sos'),rng.standard_normal(n+2000))
# Generated non-coplanar map and a single broadband transient source.
L=np.array([[0,0,0],[2.4,0,.3],[0,2.3,.9],[2.1,2.2,2.4],[1,.4,1.8]])
target=np.array([.9,1.3,1.1])
C=np.array(np.meshgrid(np.arange(.2,2.2,.1),np.arange(.2,2.2,.1),np.arange(.3,2.2,.1),indexing='ij')).reshape(3,-1).T
delays=np.linalg.norm(L-target,axis=1)/343
idx=np.arange(n)+1000
r={}
for i,(p,d) in enumerate(zip(L,delays)):
    signal=np.interp(idx-fs*d,np.arange(len(wave)),wave)+.025*rng.normal(size=n)
    signal+=.18*np.interp(idx-fs*(d+.0137),np.arange(len(wave)),wave)
    key=str(i)
    r[key]=dict(artifactId=key,physicalSensor=key,channel=0,
        qualifiedSharedCaptureClock=True,clockReceiptId='fixture-clock-'+key,captureEpoch='fixture-epoch-'+key,
        clockDomain='fixture-common',intervalStartSample=1000,sampleRate=fs,sampleCount=n,
        uncertaintySeconds=.000025,pcm=signal,qualifiedMetricMicPosition=True,
        positionMeters=p,mapFrameReceiptId='generated-metric-frame')
ids=list(r); candidates=dict(pointsMeters=C,mapFrameReceiptId='generated-metric-frame')
out=analyze_observations(ids,resolver=r.get,candidates=candidates)
print(json.dumps({k:v for k,v in out.items() if k not in ('delays','clockReceiptIds')},indent=2))
err=np.linalg.norm(np.array(out['position'])-target)
assert err<.18,err
from itertools import combinations
dt=[abs(d['deltaSeconds']-(delays[b]-delays[a])) for d,(a,b) in zip(out['delays'],combinations(range(len(r)),2))]
assert max(dt)<2/fs,dt
print('errorMeters',err,'maxTdoaErrorMicroseconds',max(dt)*1e6)
assert analyze_observations(ids,resolver=r.get)['position'] is None
r['0']['qualifiedSharedCaptureClock']=False
assert analyze_observations(ids,resolver=r.get,candidates=candidates)['reason']=='shared-physical-capture-clock-not-qualified'
r['0']['qualifiedSharedCaptureClock']=True;r['0']['qualifiedMetricMicPosition']=False
assert analyze_observations(ids,resolver=r.get,candidates=candidates)['position'] is None
print('qualified/clock/geometry generated fixture PASS')
