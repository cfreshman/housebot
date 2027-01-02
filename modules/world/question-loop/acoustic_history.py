"""On-demand extension of the existing sense_history native artifact route.

Common physical captureTime, not receiver timestamp, is the existing
observation contract. No new acquisition, persistent worker, or raw media output.
"""
import math
from fractions import Fraction
import hashlib

def unavailable(reason, inputs=()):
    return dict(status='unavailable',kind='acoustic-localization',newObservation=False,
                reason=reason,position=None,observations=list(inputs))

def analyze_history(state,store,ids,allowed,*,known_at=None,metric_provider=None):
    import sensory_workspace as sw
    if not isinstance(ids,list) or not 2<=len(ids)<=64 or len(set(ids))!=len(ids):
        raise ValueError('choose 2..64 distinct native audio references from a native-samples page')
    items=[sw.read_item(store,aid,allowed_sources=allowed,known_at=known_at) for aid in ids]
    rows=[]
    qualified=[]
    for aid,item in zip(ids,items):
        if item.get('artifactId')!=aid or item.get('kind')!='audio-native':return unavailable('original-native-audio-required',rows)
        m=item['payload']['native']; obs=m.get('observation')or{}
        if m.get('sourceId')!=item.get('source') or m.get('sha256')!=item.get('sampleSha256'):
            return unavailable('native-history-lineage-mismatch',rows)
        rows.append(dict(artifactId=aid,source=item['source'],evidenceIds=item['evidenceIds'],
                         captureEpoch=(m.get('captureClock')or{}).get('streamEpoch')))
        t=obs.get('captureTime')
        ss=obs.get('sourceTime')or{}
        # The observation envelope already defines the independent physical
        # calibration; captureTime is null for legacy and current browser.
        if not isinstance(t,dict) or not t.get('calibrationId') or not t.get('method') or not t.get('clockDomainId') or any(type(t.get(k)) is not int for k in ('startNs','endNs','uncertaintyNs')):
            continue
        if t['endNs']<=t['startNs'] or t['uncertaintyNs']<0 or obs.get('sensorId')!=item['source'] or obs.get('mediaType')!='audio' or obs.get('captureEpoch')!=rows[-1]['captureEpoch'] or obs.get('blobId')!='sha256:'+m['sha256']:
            continue
        n=item['sampleCount']; fs=item['sampleRate']
        if type(n) is not int or n<1 or not isinstance(fs,(float,int)) or not (8000<=fs<=192000):continue
        if ss.get('timebaseNumerator')!=1 or ss.get('timebaseDenominator')!=fs or type(ss.get('value')) is not int or ss.get('endValue')!=ss['value']+n:
            continue
        # Select one physical source per artifact, not two processed variants.
        # Stereo wire-channel identity alone is not a physical element witness.
        ch=m.get('channels')
        if ch!=1 or item['source'] in ('pc-mic-echo-cancelled','pc-mic-postgain'):continue
        qualified.append((item,m,t,n,fs))
    if len(qualified)!=len(ids):return unavailable('shared-physical-capture-clock-not-qualified',rows)
    if len({i['source'] for i,_,_,_,_ in qualified})!=len(ids):return unavailable('independent-microphones-required',rows)
    domains={t['clockDomainId'] for _,_,t,_,_ in qualified}
    if len(domains)!=1:return unavailable('common-physical-capture-clock-not-established',rows)
    origin=max(t['startNs'] for _,_,t,_,_ in qualified)
    # End is half-open; last actual sample must exist on every source.
    end=min(Fraction(t['endNs'])-Fraction(t['endNs']-t['startNs'],n) for _,_,t,n,_ in qualified)
    common_rate=max(8000,min(16000,int(min(Fraction(n*1_000_000_000,t['endNs']-t['startNs']) for _,_,t,n,_ in qualified))))
    count=math.floor((end-origin)*common_rate/1_000_000_000)+1
    if common_rate<8000 or count<512:return unavailable('insufficient-overlapping-calibrated-native-audio',rows)
    try:
        import numpy as np
        from scipy.interpolate import CubicSpline
        from scipy.signal import butter,sosfiltfilt
        import pyroomacoustics  # only on genuinely eligible observation requests
        from acoustic_localization import analyze_observations
    except ImportError:return unavailable('pyroomacoustics-provider-not-installed',rows)
    from native_audio_reference import resolve
    grid=np.arange(count)/common_rate
    records={}
    positions=None
    if metric_provider is not None:positions=metric_provider(items)
    for item,m,t,n,fs in qualified:
        aid=item['artifactId']
        data=resolve(state,aid,allowed,store=store)
        if hashlib.sha256(data['payload']).hexdigest()!=m['sha256']:return unavailable('native-audio-digest-mismatch',rows)
        dtype={'s16le':'<i2','s32le':'<i4','f32le':'<f4','f64le':'<f8'}.get(m['sampleFormat'])
        if dtype is None:return unavailable('unsupported-native-audio-format',rows)
        samples=np.frombuffer(data['payload'],dtype=dtype).astype(float)
        if len(samples)!=n:return unavailable('native-audio-size-mismatch',rows)
        if dtype=='<i2':samples/=32768
        elif dtype=='<i4':samples/=2147483648
        rate=n*1e9/(t['endNs']-t['startNs'])
        # Standard zero-phase low-pass anti-alias and cubic spline
        # evaluation on the common physical time grid; retrospective only.
        if rate>common_rate:samples=sosfiltfilt(butter(6,common_rate*.45,btype='low',fs=rate,output='sos'),samples)
        times=np.arange(n)/rate+(t['startNs']-origin)/1e9
        pcm=CubicSpline(times,samples,extrapolate=False)(grid)
        rec=dict(artifactId=aid,physicalSensor=item['source'],channel=0,qualifiedSharedCaptureClock=True,
                 clockReceiptId=t['calibrationId'],captureEpoch=rows[ids.index(aid)]['captureEpoch'],
                 clockDomain=t['clockDomainId'],intervalStartSample=0,sampleRate=common_rate,sampleCount=count,
                 uncertaintySeconds=t['uncertaintyNs']/1e9,pcm=pcm)
        if positions:
            p=positions['microphones'].get(aid)
            if p:rec.update({k:p[k] for k in ('qualifiedMetricMicPosition','positionMeters','mapFrameReceiptId') if k in p})
        records[aid]=rec
    result=analyze_observations(ids,resolver=records.get,candidates=positions['grid'] if positions else None)
    return dict(**result,kind='acoustic-localization',newObservation=False,observations=rows,
                physicalCaptureInterval=dict(startNs=origin,endNs=origin+round(count*1e9/common_rate),clockDomainId=next(iter(domains))))
