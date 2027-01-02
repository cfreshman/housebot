"""Actual neutral archive and history route; one selected generated source frame per mic."""
import tempfile,datetime,hashlib,json,sys
from pathlib import Path
if len(sys.argv)!=2:raise SystemExit("usage: python -B tests/acoustic-history.py NEUTRAL_ASSEMBLY")
stage=Path(sys.argv[1]).resolve()
sys.path[:0]=[str(stage/"housebot/research/question-loop-stage"),str(stage/"housebot/src")]
import numpy as np
from scipy.signal import butter,sosfilt
from housebot.runtime.observation import pcm_observation
from native_audio_reference import _register
import sensor_archive
from history_sensor import execute
from acoustic_history import analyze_history

fs=16000; n=16000
at=datetime.datetime.now(datetime.timezone.utc)
iso=lambda d:d.isoformat()
now=at.timestamp()
rng=np.random.default_rng(42)
wave=sosfilt(butter(4,[500,3800],btype='band',fs=fs,output='sos'),rng.standard_normal(n+2000))
with tempfile.TemporaryDirectory() as tmp:
    state=Path(tmp); root=state/'archive';root.mkdir()
    (state/'historical-sensor-policy.json').write_text(json.dumps(dict(root=str(root),enabled=True,retentionSeconds=604800)))
    truth=[0,.0012,.0034]
    def build(qualified):
        ids=[]; sources=[]
        for i,d in enumerate(truth):
            src=f'generated-mic-{i}'; sources.append(src)
            rate=16000 if i!=1 else 48000
            length=rate//4 # within native 16,384-frame producer contract
            start_ns=1_000_000_000+ (i*10000 if qualified else 0)
            signal=np.interp((np.arange(length)/rate+(start_ns-1_000_000_000)/1e9-d)*fs+1000,np.arange(len(wave)),wave)*.1
            raw=signal.astype('<f4').tobytes(); sha=hashlib.sha256(raw).hexdigest()
            capture=dict(startNs=start_ns,endNs=start_ns+250_000_000,clockDomainId='generated-common',uncertaintyNs=25000,method='generated independent physical sample clock',calibrationId='generated-calibration-'+src) if qualified else None
            meta=dict(source=src,mediaType='audio-native',startAt=iso(at-datetime.timedelta(milliseconds=250)),endAt=iso(at),observedAt=iso(at),
                sampleRate=rate,channels=1,sampleCount=length,sampleFormat='f32le',layout='interleaved',sha256=sha,
                captureClock=dict(streamEpoch='generated-'+src,sequence=1,sampleTime=0),
                observation=pcm_observation(src,src+':native-pcm','generated-'+src,0,length,rate,source_domain_id=src+':samples',arrival_ns=round(now*1e9),arrival_domain_id='generated-arrival',evidence_id='sha256:'+sha,capture_time=capture))
            # Separate qualified/unqualified artifact lineage with distinct clock calibrations.
            t=now+(0.001 if qualified else 0.0)
            assert sensor_archive.store(root,[(t,meta,raw)],shard=True)==1
            ids.append(_register(state,src,t,meta,[f'generated-mic-{k}' for k in range(len(truth))])['artifactId'])
        return ids,sources
    ids,sources=build(False)
    result=execute(state,None,dict(kind='acoustic-localization',nativeArtifactIds=ids),sources,store=state)
    assert result['reason']=='shared-physical-capture-clock-not-qualified' and result['position'] is None
    ids,sources=build(True)
    result=execute(state,None,dict(kind='acoustic-localization',nativeArtifactIds=ids),sources,store=state)
    assert result['status']=='tdoa-hypotheses',result
    assert result['position'] is None
    from itertools import combinations
    errors=[abs(d['deltaSeconds']-(truth[b]-truth[a])) for d,(a,b) in zip(result['delays'],combinations(range(len(truth)),2))]
    assert max(errors)<.00015, errors
    print('true existing history route, archive resolver, 16/48k native clock interpolation, max error microseconds',max(errors)*1e6)
    try: execute(state,None,dict(kind='acoustic-localization',nativeArtifactIds=ids),sources[:1],store=state)
    except ValueError:pass
    else: raise AssertionError('source scope altered')
    print('honest deferral, qualified future input, and source scope PASS')
