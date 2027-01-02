"""Reference-only localization adapter for retained time-aligned microphone arrays.

A trusted, local evidence resolver must bind each observation to an immutable
audio artifact, physical hardware channel, sample clock mapping and optional
metric map geometry. Neither receiver arrival time nor a processed copy of
one microphone qualifies as an independent synchronized sensor. Returns
hypotheses; does not capture, emit, store, or modify map state.
"""
import numpy as np
from itertools import combinations

def _defer(reason):
    return {'status':'unavailable','reason':reason,'position':None}

def analyze_observations(artifact_ids, *, resolver, candidates=None, speed=343.0):
    """Resolver-owned receipts; candidates from current verified metric map, never caller geometry description."""
    if not isinstance(artifact_ids,(tuple,list)) or len(set(artifact_ids)) != len(artifact_ids) or len(artifact_ids)<2:
        return _defer('independent-microphones-required')
    records=[resolver(i) for i in artifact_ids]
    if any(not r or r.get('artifactId')!=i for i,r in zip(artifact_ids,records)):
        return _defer('unresolved-audio-artifact')
    identities=[(r.get('physicalSensor'),r.get('channel')) for r in records]
    if any(not s or type(ch) is not int for s,ch in identities) or len(set(identities))!=len(identities):
        return _defer('independent-microphones-required')
    # Physical-clock witness supplies common sample-grid interval, with prior
    # route-specific fractional resampling already applied by the trusted resolver.
    keys=('clockDomain','intervalStartSample','sampleRate','sampleCount')
    if any(r.get('qualifiedSharedCaptureClock') is not True or not r.get('clockReceiptId')
           or not r.get('captureEpoch') or any(r.get(k) is None for k in keys)
           or not isinstance(r.get('uncertaintySeconds'),(int,float)) or not np.isfinite(r['uncertaintySeconds'])
           or r['uncertaintySeconds']<0 for r in records):
        return _defer('shared-physical-capture-clock-not-qualified')
    if any(tuple(r[k] for k in keys)!=tuple(records[0][k] for k in keys) for r in records):
        return _defer('common-sample-interval-not-resolved')
    fs=records[0]['sampleRate']; n=records[0]['sampleCount']
    if type(fs) is not int or fs<8000 or type(n) is not int or n<512:
        return _defer('insufficient-audio')
    x=np.asarray([r['pcm'] for r in records],dtype=float)
    if x.shape!=(len(records),n) or not np.all(np.isfinite(x)) or np.any(np.std(x,axis=1)<1e-8):
        return _defer('insufficient-audio')
    from pyroomacoustics.experimental.localization import tdoa
    # Native implementation takes x1 * conj(x2): give later channel first.
    delays=[]
    for a,b in combinations(range(len(records)),2):
        seconds=float(tdoa(x[b],x[a],fs=fs,interp=1,phat=True))
        if not np.isfinite(seconds): return _defer('nonfinite-delay')
        u=records[a]['uncertaintySeconds']+records[b]['uncertaintySeconds']+1/fs
        delays.append(dict(fromArtifact=artifact_ids[a],toArtifact=artifact_ids[b],
                           deltaSeconds=seconds,uncertaintySeconds=u))
    receipt={'status':'tdoa-hypotheses','method':'pyroomacoustics GCC-PHAT',
             'delays':delays,'position':None,'clockReceiptIds':[r['clockReceiptId'] for r in records]}
    if candidates is None:return receipt
    frames={r.get('mapFrameReceiptId') for r in records}
    if len(frames)!=1 or None in frames or any(r.get('qualifiedMetricMicPosition') is not True for r in records):
        receipt['positionReason']='metric-microphone-geometry-not-qualified';return receipt
    L=np.asarray([r['positionMeters'] for r in records],float).T
    C=np.asarray(candidates['pointsMeters'],float)
    if L.shape!=(3,len(records)) or not np.isfinite(L).all() or C.ndim!=2 or C.shape[1]!=3 or not len(C) or not np.isfinite(C).all():
        receipt['positionReason']='invalid-metric-geometry';return receipt
    if candidates.get('mapFrameReceiptId')!=next(iter(frames)):
        receipt['positionReason']='map-frame-mismatch';return receipt
    if len(records)<4 or np.linalg.matrix_rank(L-L.mean(axis=1,keepdims=True))<3:
        receipt['positionReason']='three-dimensional-array-not-observed';return receipt
    # A delay outside the physical baseline is inconsistent, not a position.
    for d,(a,b) in zip(delays,combinations(range(len(records)),2)):
        if abs(d['deltaSeconds'])>np.linalg.norm(L[:,a]-L[:,b])/speed+d['uncertaintySeconds']:
            receipt['positionReason']='delay-inconsistent-with-metric-baseline';return receipt
    import pyroomacoustics as pra
    from pyroomacoustics.doa.doa import ModeVector
    from pyroomacoustics.doa.grid import Grid
    # Upstream 0.11.1 DOA constructor does not forward mode to ModeVector;
    # GridSphere additionally normalizes Cartesian inputs to radius one.
    # Explicitly provide upstream near-field ModeVector over a metric grid, then
    # run the unchanged upstream SRP algorithm and select its single maximum.
    class MetricGrid(Grid):
        def __init__(self,p):
            super().__init__(len(p));self.cartesian[:]=p.T;self.dim=3
        def find_peaks(self,k=1):
            return np.argsort(self.values)[-k:][::-1]
    fft=512; hop=256
    X=np.stack([np.fft.rfft(x[:,i:i+fft]*np.hanning(fft),axis=1)
              for i in range(0,n-fft+1,hop)],axis=2)
    model=pra.doa.SRP(L,fs,fft,c=speed,dim=3,n_grid=16)
    model.grid=MetricGrid(C)
    model.mode_vec=ModeVector(L,fs,fft,speed,model.grid,mode='near')
    # Near-field delay is positive propagation; SRP covariance convention requires negative steering phase.
    model.mode_vec.omega *= -1
    model.locate_sources(X,freq_range=[500.,min(4000.,fs*.45)])
    values=model.grid.values
    if not np.all(np.isfinite(values)):
        receipt['positionReason']='nonfinite-spatial-spectrum';return receipt
    i=int(model.src_idx[0])
    receipt.update(status='position-hypothesis',method='pyroomacoustics SRP-PHAT (near-field ModeVector)',
                   position=C[i].tolist(),mapFrameReceiptId=next(iter(frames)),
                   spectrumPeak=float(values[i]),searchedCandidates=len(C),
                   note='Single strongest sampled metric-grid hypothesis; not a calibrated confidence or map write.')
    return receipt


def inspect_history_selection(state, artifact_ids, *, allowed_sources, known_at=None):
    """Bind existing real history descriptors without materializing retained PCM.

    The existing typed history reference is authoritative for source and sample
    identity. It is explicitly *not* an absolute ADC phase or metric placement
    witness. This adapter provides the honest automatic deferral until the
    existing capture-clock/geometry producers can supply such a witness.
    """
    import sensory_workspace as sw
    rows=[]
    for aid in artifact_ids:
        item=sw.read_item(state,aid,allowed_sources=allowed_sources,known_at=known_at)
        if item.get('kind')!='audio-native':return _defer('original-native-audio-required')
        native=item['payload']['native']
        clock=native.get('captureClock') or {}
        if native.get('sourceId')!=item.get('source') or native.get('sha256')!=item.get('sampleSha256'):
            return _defer('native-history-lineage-mismatch')
        rows.append(dict(artifactId=item['artifactId'],sampleRate=item['sampleRate'],channels=item['channels'],
            sampleCount=item['sampleCount'],captureEpoch=clock.get('streamEpoch'),
            evidenceIds=item['evidenceIds']))
    return dict(**_defer('shared-physical-capture-clock-not-qualified'),observations=rows,
        basis='Exact history artifacts identified; no synchronized physical ADC phase or qualified metric microphone geometry in existing descriptor.')
