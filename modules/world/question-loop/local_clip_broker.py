"""Bounded local sensor sample ring and timestamped retrieval. No inference, network, camera ownership.

Raw samples are in bounded Windows named shared-memory slots, never written to disk.
Only ordinary local provider callers receive bytes; receipts never contain media or file paths.
"""
import argparse,datetime as dt,hashlib,io,json,math,os,re,sys,time,uuid,wave
from pathlib import Path
import numpy as np
import struct
from multiprocessing import shared_memory
from world_region import read,optional,sha,stamp,sphere_crop
from question_evidence import canonical
from ask_decision_adapter import image_region
RETENTION=30.;AUDIO_RETENTION=3600.;MAX_SECONDS=10.;RATE=16000;WINDOW=15600
AUDIO_SLOT_MS=400;AUDIO_SLOTS=9000;AUDIO_SLOT_BYTES=40000
ROOT=Path(__file__).resolve().parent.parent.parent/'state'
def digest(b):return hashlib.sha256(b).hexdigest()
def iso(t):return dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat()
def root_for(state):return Path(state)/'local-clip-ring'
HEADER=struct.Struct('<QII')
OWNED={}
def ring_spec(source):
    return (128,40000) if source=='pc-mic' else (64,300000)
def ring_name(source):
    if not re.fullmatch('[A-Za-z0-9_-]{1,80}',source):raise ValueError('source')
    return 'housebot_local_clip_v1_'+source
def owner_ring(source):
    if source not in OWNED:
        count,size=ring_spec(source);name=ring_name(source)
        try:OWNED[source]=shared_memory.SharedMemory(name=name,create=True,size=count*size)
        except FileExistsError:OWNED[source]=shared_memory.SharedMemory(name=name,create=False)
    return OWNED[source]
def write_slot(state,source,slot,meta,raw):
    count,size=ring_spec(source);sh=owner_ring(source)
    encoded=json.dumps(meta,separators=(',',':'),allow_nan=False).encode()
    if HEADER.size+len(encoded)+len(raw)>size:return
    pos=(slot%count)*size;seq=time.time_ns()&~1
    HEADER.pack_into(sh.buf,pos,seq|1,len(encoded),len(raw))
    sh.buf[pos+HEADER.size:pos+HEADER.size+len(encoded)]=encoded
    sh.buf[pos+HEADER.size+len(encoded):pos+HEADER.size+len(encoded)+len(raw)]=raw
    struct.pack_into('<Q',sh.buf,pos,seq)
def read_slot(sh,source,slot):
    count,size=ring_spec(source);pos=slot*size
    seq,n,m=HEADER.unpack_from(sh.buf,pos)
    if not seq or seq&1 or not n or not m or HEADER.size+n+m>size:return None
    header=bytes(sh.buf[pos+HEADER.size:pos+HEADER.size+n]);b=bytes(sh.buf[pos+HEADER.size+n:pos+HEADER.size+n+m])
    if struct.unpack_from('<Q',sh.buf,pos)[0]!=seq:return None
    try:j=json.loads(header)
    except ValueError:return None
    if digest(b)!=j.get('sha256'):return None
    return j,b
def clean(state,now=None):
    now=time.time() if now is None else now
    # Owner clears only its own expired slots. On Windows a shared-memory block is
    # released when its last process handle closes: no durable raw files after crash.
    for source,sh in list(OWNED.items()):
        count,size=ring_spec(source)
        for i in range(count):
            pos=i*size;seq,n,m=HEADER.unpack_from(sh.buf,pos)
            if not seq or seq&1:continue
            if (now-seq/1e9)>RETENTION:
                struct.pack_into('<Q',sh.buf,pos,seq|1)
                sh.buf[pos:pos+size]=b'\0'*size
def put_audio(state,pcm,end_ms,source="pc-mic",processing=None):
    if source not in ("pc-mic","pc-mic-echo-cancelled"):raise ValueError("unknown microphone source")
    if len(pcm)!=WINDOW*2:return
    end=end_ms/1000.
    if not -.5<=time.time()-end<=2:return
    start=end-WINDOW/RATE
    meta={'source':source,'mediaType':'audio-window','observedAt':iso(end),'startAt':iso(start),'endAt':iso(end),'sampleRate':RATE,'channels':1,'sampleFormat':'s16le','sampleCount':WINDOW,'sha256':digest(pcm),'timeBasis':'PC microphone callback end time; nominal 16kHz sample interval, not synchronized exposure'}
    if processing is not None:
        if source!="pc-mic-echo-cancelled" or not isinstance(processing,dict) or processing.get("schema")!=1 or processing.get("sampleCount")!=WINDOW:raise ValueError("invalid AEC processing quality")
        counts=[processing.get(k) for k in ("cancelledSamples","verifiedSilentSamples","passthroughSamples","partialCoverageSamples")]
        if any(type(v)is not int or not 0<=v<=WINDOW for v in counts) or sum(counts[:3])!=WINDOW:raise ValueError("invalid processing sample accounting")
        if processing.get("fullyVerified")!=(counts[2]==0 and counts[3]==0):raise ValueError("incorrect processing verification")
        meta["processing"]=processing
    # A fixed disk-backed rolling hour avoids reserving hundreds of MiB of host RAM.
    path=root_for(state)/(source+'-hour.bin');path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        try:
            with path.open('xb') as f:f.truncate(AUDIO_SLOTS*AUDIO_SLOT_BYTES)
        except FileExistsError:pass
    if path.stat().st_size!=AUDIO_SLOTS*AUDIO_SLOT_BYTES:raise ValueError('invalid rolling audio ring size')
    encoded=json.dumps(meta,separators=(',',':'),allow_nan=False).encode();pos=(int(end_ms//AUDIO_SLOT_MS)%AUDIO_SLOTS)*AUDIO_SLOT_BYTES;seq=time.time_ns()&~1
    if HEADER.size+len(encoded)+len(pcm)>AUDIO_SLOT_BYTES:raise ValueError('audio slot too small')
    with path.open('r+b',buffering=0) as f:
        f.seek(pos);f.write(HEADER.pack(seq|1,len(encoded),len(pcm)));f.write(encoded);f.write(pcm);f.seek(pos);f.write(struct.pack('<Q',seq))

def audio_disk_samples(state,start,end,source='pc-mic'):
    from microphone_registry import source_ids
    if source not in source_ids(state):raise ValueError('unknown microphone source')
    path=root_for(state)/(source+'-hour.bin');out=[];now=time.time()
    try:f=path.open('rb',buffering=0)
    except FileNotFoundError:return out
    with f:
        # Seek only the requested clip's overlapping timestamp slots, never scan the whole hour.
        lo=int(start*1000//AUDIO_SLOT_MS)-1;hi=int((end+WINDOW/RATE)*1000//AUDIO_SLOT_MS)+2
        for absolute_slot in range(lo,hi+1):
            pos=(absolute_slot%AUDIO_SLOTS)*AUDIO_SLOT_BYTES;f.seek(pos);h=f.read(HEADER.size)
            if len(h)!=HEADER.size:continue
            seq,n,m=HEADER.unpack(h)
            if not seq or seq&1 or not n or m!=WINDOW*2 or HEADER.size+n+m>AUDIO_SLOT_BYTES:continue
            h=f.read(n);b=f.read(m);f.seek(pos);check=f.read(8)
            if len(check)!=8 or struct.unpack('<Q',check)[0]!=seq or len(b)!=m:continue
            try:meta=json.loads(h)
            except ValueError:continue
            at=stamp(meta.get('observedAt'));a=stamp(meta.get('startAt'))
            if at is None or a is None or now-at>AUDIO_RETENTION or meta.get('source')!=source or meta.get('mediaType')!='audio-window' or digest(b)!=meta.get('sha256'):continue
            if a<end and at>start:out.append((at,meta,b))
    return sorted(out,key=lambda x:x[0])
def capture_view(state,src):
    from browser_sensor_registry import ids as external_ids
    if src in external_ids(state,'camera'):
        from external_camera_ring import latest
        row=latest(src)
        if row is None:return None
        t,m,raw=row
        return {**m,'worldGeometryEligible':False,'imageCoordinateUnits':'normalized parent [0,1]','frameVersion':m['observedAt']+':'+m['sha256']},raw,t
    p=state/'segmentation-input'/f'{src}.json'
    pre=read(p);raw=(p.with_suffix('.jpg')).read_bytes();post=read(p)
    if pre!=post or post.get('source')!=src or digest(raw)!=post.get('sha256'):return None
    t=stamp(post.get('observedAt'))
    if t is None or not -.5<=time.time()-t<=2:return None
    epoch=optional(state/f'camera-lens-epoch-{src}.json');auth=optional(state/'camera-calibration-status.json');a=auth.get('sources',{}).get(src,{})
    trp=state/'calibration/reference-display-transform.json';regp=state/'calibration'/f'{src}-registration.json'
    reg=optional(regp);tr=optional(trp);rg=reg.get('registeredAt');rh=sha(regp) if reg else None;lc=reg.get('lensCalibration') or {}
    exact=(auth.get('authority')=='independent-camera-registration' and a.get('state')=='registered' and a.get('validCameraGeometry') is True and a.get('frameSha256')==post['sha256'] and a.get('observedAt')==post['observedAt'] and a.get('registrationGeneration')==rg and a.get('registrationSha256')==rh and a.get('lensEpoch')==epoch.get('epoch')==lc.get('epoch') and epoch.get('phase')=='settled' and lc.get('validated') is True and epoch.get('requestedMode')==lc.get('requestedMode') and epoch.get('readbackMode')==lc.get('reportedMode'))
    m={'source':src,'mediaType':'video-frame','observedAt':post['observedAt'],'sha256':post['sha256'],'width':post['width'],'height':post['height'],'sourceFrameWidth':post.get('sourceFrameWidth'),'sourceFrameHeight':post.get('sourceFrameHeight'),'captureClock':post.get('captureClock'),'lensEpoch':epoch.get('epoch'),'lensRequestedMode':epoch.get('requestedMode'),'lensReportedMode':epoch.get('readbackMode'),'registrationGeneration':rg if exact else None,'frameVersion':post['observedAt']+':'+post['sha256'],'timeBasis':'receiver arrival; source PTS relative','imageCoordinateUnits':'normalized parent [0,1]','worldGeometryEligible':bool(exact)}
    if reg and tr and epoch.get('phase')=='settled' and lc.get('validated') is True and epoch.get('epoch')==lc.get('epoch') and epoch.get('requestedMode')==lc.get('requestedMode') and epoch.get('readbackMode')==lc.get('reportedMode'):
        m['historicalCalibration']={'registration':reg,'registrationSha256':rh,'mapTransformSha256':sha(trp),'mapBasis':tr['basis'],'units':tr['units'],'alignment':a.get('alignment'),'authorityObservedAt':a.get('observedAt') if exact else None,'lensEpoch':lc['epoch'],'expectedGeneration':rg}
    return m,raw,t
def collect(state):
    state=Path(state);seen={};written={};slots={};bysha={};calibrated={};sources=[];last_registry=last_clean=last_status=0
    while True:
        now=time.time()
        try:
            if now-last_registry>5 or not sources:
                room=read(state/'station-room.json')
                sources=[x['id'] for x in room['cameras'] if re.fullmatch('[A-Za-z0-9_-]{1,80}',x.get('id',''))];last_registry=now
            for src in sources:
                try:
                    sample=capture_view(state,src)
                    if sample is None:continue
                    m,raw,t=sample;key=(m['sha256'],m['worldGeometryEligible'])
                    # Attach delayed independent authority to the exact retained frame, even
                    # if a newer source sample already arrived. No stale calibration inference.
                    authority=optional(state/'camera-calibration-status.json');a=authority.get('sources',{}).get(src,{})
                    old=bysha.get(src,{}).get(a.get('frameSha256'))
                    if old is not None and authority.get('authority')=='independent-camera-registration' and a.get('validCameraGeometry') is True and a.get('state')=='registered':
                        sh=owner_ring(src);retained=read_slot(sh,src,old)
                        if retained is not None:
                            h,b=retained;c=h.get('historicalCalibration',{})
                            if not h.get('worldGeometryEligible') and h.get('sha256')==a.get('frameSha256') and h.get('observedAt')==a.get('observedAt') and c.get('expectedGeneration')==a.get('registrationGeneration') and c.get('registrationSha256')==a.get('registrationSha256') and c.get('lensEpoch')==a.get('lensEpoch'):
                                c.update(alignment=a.get('alignment'),authorityObservedAt=a.get('observedAt'));h.update(worldGeometryEligible=True,registrationGeneration=a.get('registrationGeneration'));write_slot(state,src,old,h,b);calibrated[src]=h['observedAt']
                    if seen.get(src)==key:continue
                    # Same frame is updated if exact independent authority arrives later;
                    # source timestamp and sample identity remain unchanged.
                    slot=slots.get(src,(-1,None));idx=(slot[0]+1)%64 if slot[1]!=m["sha256"] else slot[0];slots[src]=(idx,m["sha256"]);write_slot(state,src,idx,m,raw);seen[src]=key;index=bysha.setdefault(src,{})
                    for k,v in list(index.items()):
                        if v==idx:index.pop(k,None)
                    index[m["sha256"]]=idx
                    if m["worldGeometryEligible"]:calibrated[src]=m["observedAt"]
                    written[src]={'observedAt':m['observedAt'],'sha256':m['sha256'],'worldGeometryEligible':m['worldGeometryEligible']}
                except (OSError,ValueError,KeyError,TypeError):continue
            if now-last_clean>2:clean(state,now);last_clean=now
            if now-last_status>2:
                r=root_for(state);r.mkdir(exist_ok=True);p=r/'status.json';tmp=r/'status.tmp'
                tmp.write_text(json.dumps({'schema':1,'at':iso(now),'retentionSeconds':RETENTION,'audioRetentionSeconds':AUDIO_RETENTION,'videoCadence':'existing broker current sample cadence; actual timestamps retained','sources':written,'lastExactCalibratedSamples':calibrated,'audioSource':'pc-mic','rawDataOutsideLocalHost':False}),encoding='utf8');os.replace(tmp,p);last_status=now
        except (OSError,ValueError,KeyError,TypeError):pass
        time.sleep(.18)
def live_samples(state,source,start,end,media):
    from microphone_registry import source_ids
    from browser_sensor_registry import ids as browser_ids
    if source in browser_ids(state):
        if media=='video-frame':
            from external_camera_ring import frames
            return frames(source,start,end)
        return [] # External audio uses its exact durable archive.
    if source in source_ids(state) and media=='audio-window':return audio_disk_samples(state,start,end,source)
    count,size=ring_spec(source)
    try:sh=shared_memory.SharedMemory(name=ring_name(source),create=False)
    except FileNotFoundError:return []
    out=[]
    try:
        for i in range(count):
            item=read_slot(sh,source,i)
            if item is None:continue
            m,b=item;at=stamp(m.get('observedAt'))
            if at is None or time.time()-at>RETENTION or m.get('source')!=source or m.get('mediaType')!=media:continue
            if media=='video-frame' and start<=at<=end or media=='audio-window' and stamp(m['startAt'])<end and at>start:out.append((at,m,b))
    finally:sh.close()
    return sorted(out,key=lambda x:x[0])
def samples(state,source,start,end,media):
    from sensor_archive import archived,merge
    live_limit=AUDIO_RETENTION if media=='audio-window' else RETENTION
    # An entirely historical interval does not touch active shared memory.
    live=live_samples(state,source,start,end,media) if end>=time.time()-live_limit else []
    if media=='video-frame':
        from camera_history_index import samples as camera_samples
        return camera_samples(state,source,start,end,live)
    retained=archived(state,source,start,end,media)
    originals={m.get('packetIdentity') for _,m,_ in live if m.get('packetIdentity')}
    if originals:retained=[x for x in retained if x[1].get('packetIdentity') not in originals]
    return merge(live,retained)
# Legacy AudioEventTap writes the last 15,600 mono samples every six
# 1,280-sample callbacks. A single missed write still leaves a 240-sample
# overlap. Callback milliseconds are estimates, never PCM slice indices.
_CALLBACK_SAMPLES = 1280
_HOP = 6 * _CALLBACK_SAMPLES
_SAMPLE_NS = 1_000_000_000 // RATE

def _audio_ns(t):
    # ISO requests and the broker clock have microsecond resolution.
    return round(t * 1_000_000) * 1000

def _audio_join(left, right):
    """Return (advance in samples or None, evidence) for full, verified windows."""
    ta, ma, a = left
    tb, mb, b = right
    if ma.get('streamEpoch') != mb.get('streamEpoch'):
        return None, 'stream-epoch-change'
    # Canonical local and remote windows both retain a source-relative sample
    # lattice. Local WASAPI has no remote packet sequence. Its independently
    # witnessed integer spans and exact overlapping PCM are the join authority.
    oa,ob=ma.get('observation'),mb.get('observation')
    if isinstance(oa,dict) and isinstance(ob,dict):
        def exact(meta,obs):
            st=obs.get('sourceTime') or {}
            ids=(obs.get('sensorId'),obs.get('streamId'),obs.get('captureEpoch'),st.get('domainId'))
            lo,hi=st.get('value'),st.get('endValue')
            if (obs.get('mediaType')!='audio' or any(not isinstance(v,str) or not v for v in ids)
                    or st.get('timebaseNumerator')!=1 or st.get('timebaseDenominator')!=RATE
                    or type(lo)is not int or type(hi)is not int or hi-lo!=WINDOW
                    or obs.get('blobId')!='sha256:'+str(meta.get('sha256'))):return None
            return ids,lo,hi
        ca,cb=exact(ma,oa),exact(mb,ob)
        if ca is None or cb is None:return None,'invalid-canonical-sample-span'
        if ma.get('source')!=mb.get('source') or ca[0]!=cb[0]:return None,'canonical-stream-change'
        hop=cb[1]-ca[1]
        # The existing full-window tap advances by _HOP. A missed write can
        # still have genuine overlap at two hops; larger advances are a gap.
        if hop not in (_HOP,2*_HOP) or hop>=WINDOW or cb[2]-ca[2]!=hop:return None,'canonical-counter-gap'
        return (hop,'exact-pcm-overlap') if len(a)==len(b)==2*WINDOW and b.startswith(a[2*hop:]) else (None,'pcm-mismatch')
    # A remote microphone provides exact source-relative sample counters from its
    # bounded capture pipeline. Receiver UTC jitter cannot establish or break PCM continuity.
    ca,cb=ma.get('captureClock') or {},mb.get('captureClock') or {}
    sa,sb=ca.get('sampleEnd'),cb.get('sampleEnd')
    if type(sa) is int or type(sb) is int:
        if ma.get('source')!=mb.get('source') or ca.get('streamEpoch')!=cb.get('streamEpoch') or type(sa)is not int or type(sb)is not int or cb.get('sequence')!=ca.get('sequence',-2)+1 or sb-sa!=_HOP:
            return None,'remote-counter-gap'
        overlap=a[2*_HOP:]
        return (_HOP,'exact-pcm-overlap') if b.startswith(overlap) else (None,'pcm-mismatch')
    elapsed = _audio_ns(tb) - _audio_ns(ta)
    if elapsed <= 0 or elapsed >= WINDOW * _SAMPLE_NS:
        return None, 'no-clock-overlap'
    # Look only at possible whole tap strides. No correlation maximization
    # or clock-based trimming: periodic audio could have many apparent lags.
    for hop in range(_HOP, WINDOW, _HOP):
        jitter = abs(elapsed - hop * _SAMPLE_NS)
        if jitter * 2 >= _CALLBACK_SAMPLES * _SAMPLE_NS:
            continue  # cannot place this callback within half a block
        overlap = a[2*hop:]
        if not b.startswith(overlap):
            return None, 'pcm-mismatch'
        if a.find(overlap) < 2*hop or b.find(overlap, 2) >= 0:
            # Silence/repeats cannot prove an offset. Preserve a regular
            # cadence, but do not bridge a missing write on repeats alone.
            if hop != _HOP:
                return None, 'ambiguous-after-missed-write'
            return hop, 'cadence-repeated-pcm'
        return hop, 'exact-pcm-overlap'
    return None, 'off-cadence'

def make_audio(items,start,end,*,_single_origin_ns=None,source='pc-mic'):
    """Join full windows first, then slice each continuous run exactly once."""
    from statistics import median_low
    start_ns, end_ns = _audio_ns(start), _audio_ns(end)
    def at(ns):
        return iso(ns / 1_000_000_000)
    result = {'source':source, 'requestedStart':iso(start), 'requestedEnd':iso(end),
              'clockUncertaintyMs':None, 'stitchVersion':'pcm-hop-v1',
              'timeBasis':'Sample-count time anchored to median callback/receiver estimates per run. '
                          'No ADC clock, measured absolute error or camera synchronization. '
                          'Cadence-only joins are flagged. No inserted silence.'}
    # audio_disk_samples has already checked SHA-256 and slot stability.
    # Start a new run at every unverified boundary, even on overlapping clocks.
    groups = []
    previous = None
    for item in items:
        t, meta, pcm = item
        if len(pcm) != 2*WINDOW or meta.get('sampleRate') != RATE or meta.get('channels') != 1 or meta.get('sampleFormat') != 's16le':
            previous = None
            continue
        hop, why = _audio_join(previous, item) if previous else (None, 'start')
        if hop is None:
            groups.append([])
            offset = 0
        else:
            offset += hop
        groups[-1].append((item, offset, why))
        previous = item

    runs, windows, coverage = [], [], []
    for group in groups:
        # Median implied origin keeps callback jitter out of the waveform.
        # Preserve observed callback times and residuals for uncertainty.
        origins = [_audio_ns(t) - (offset + WINDOW)*_SAMPLE_NS
                   for (t, _, _), offset, _ in group]
        # An optional successor may change the median by a callback jitter
        # interval. Do not move any already selected sample on a tail read.
        origin = (_single_origin_ns if _single_origin_ns is not None and len(groups)==1
                  else median_low(origins))
        total = group[-1][1] + WINDOW
        first = max(start_ns, origin)
        last = min(end_ns, origin + total*_SAMPLE_NS)
        lo = (first - origin + _SAMPLE_NS - 1) // _SAMPLE_NS
        hi = (last - origin) // _SAMPLE_NS
        if hi <= lo:
            continue
        run_id = len(runs)
        parts = []
        for (t, m, pcm), offset, why in group:
            # Each window supplies only the samples up to the next start.
            # The following window owns the exact, already-compared overlap.
            parts.append(pcm)
            windows.append({'windowSha256':m['sha256'], 'run':run_id,
                            'startAt':at(max(start_ns, _audio_ns(t)-WINDOW*_SAMPLE_NS)),
                            'endAt':at(min(end_ns, _audio_ns(t))),
                            'callbackEndAt':m['endAt'], 'runOffsetSamples':offset, 'processing':m.get('processing'),
                            'join':why})
        raw = b''.join(pcm[:2*(group[i+1][1]-group[i][1])] if i+1<len(group) else pcm
                       for i, pcm in enumerate(parts))
        snippet = raw[2*lo:2*hi]
        info = {'originAt':at(origin), 'sampleSlice':[lo,hi], 'sampleCount':hi-lo,
                'actualStartAt':at(origin + lo*_SAMPLE_NS), 'actualEndAt':at(origin + hi*_SAMPLE_NS),
                'maxCallbackResidualMs':max(abs(o-origin) for o in origins)/1e6,
                'cadenceOnlyJoins':sum(why == 'cadence-repeated-pcm' for _,_,why in group)}
        runs.append((info, snippet))
        coverage.append((first, last))

    # Distinguish absent samples from real spans excluded by the longest-run
    # interface. Subsample inward rounding at request edges is not a dropout.
    cursor, gaps = start_ns, []
    for first,last in sorted(coverage):
        if first > cursor:
            gaps.append([at(cursor),at(first)])
        cursor = max(cursor,last)
    if cursor < end_ns:
        gaps.append([at(cursor),at(end_ns)])
    result.update(gaps=gaps, windows=windows, runs=[r[0] for r in runs])
    if not runs:
        return None, dict(result, status='unavailable')
    selected = max(range(len(runs)), key=lambda i: len(runs[i][1]))
    info, pcm = runs[selected]
    others = [[r['actualStartAt'],r['actualEndAt']] for i,(r,_) in enumerate(runs) if i != selected]
    buf = io.BytesIO()
    with wave.open(buf,'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    data = buf.getvalue()
    result.update(status='partial' if gaps or others else 'complete',
                  actualStartAt=info['actualStartAt'],actualEndAt=info['actualEndAt'],
                  sampleRate=RATE,channels=1,sampleCount=info['sampleCount'],sha256=digest(data),
                  selectedRun=selected,otherRunsNotReturned=others)
    return data,result
def _tail_plan(coverage):
    """At most one normal tap publication, for an incomplete right edge only."""
    if (coverage.get('status')!='partial' or len(coverage.get('runs',()))!=1 or
            not coverage.get('windows') or not coverage.get('gaps') or
            coverage['gaps'][-1][1]!=coverage['requestedEnd']):
        return None
    run=coverage['runs'][0]
    last=coverage['windows'][-1]
    hi=run['sampleSlice'][1]
    if hi!=last['runOffsetSamples']+WINDOW:
        return None
    origin=_audio_ns(stamp(run['originAt']))
    target=_audio_ns(stamp(coverage['requestedEnd']))
    callback=_audio_ns(stamp(last['callbackEndAt']))
    extra=(target-origin-hi*_SAMPLE_NS)//_SAMPLE_NS
    if not 0<extra<=_HOP or not 0<target-callback<=_HOP*_SAMPLE_NS:
        return None
    # One normal hop plus one 80 ms block of publication slack. No polling.
    return origin, extra, callback+(_HOP+_CALLBACK_SAMPLES)*_SAMPLE_NS

def _microphone_window(state,start,end,live,source='pc-mic'):
    items=samples(state,source,start,end,'audio-window')
    first=make_audio(items,start,end,source=source)
    if not live or not items or source.startswith('browser-'):
        return first
    _,coverage=first
    plan=_tail_plan(coverage)
    if plan is None or items[-1][1]['sha256']!=coverage['windows'][-1]['windowSha256']:
        return first
    origin,extra,deadline=plan
    wall=time.time_ns()
    monotonic=time.monotonic_ns()
    if wall<_audio_ns(end) or wall>deadline:
        return first
    time.sleep((deadline-wall)/1e9)
    now=time.time_ns()
    elapsed=time.monotonic_ns()-monotonic
    if (abs((now-wall)-elapsed)*2>=_CALLBACK_SAMPLES*_SAMPLE_NS or
            elapsed>(_HOP+_CALLBACK_SAMPLES)*_SAMPLE_NS):
        return first
    try:
        # Read once from the existing ring, after cameras are fixed and
        # before model admission. Never change the original request bounds.
        later=audio_disk_samples(state,items[-1][0],end,source)
        if not later or later[0][0]<end or _audio_ns(later[0][0])>now:
            return first
        if _audio_join(items[-1],later[0])!=(_HOP,'exact-pcm-overlap'):
            return first
        data,updated=make_audio(items+[later[0]],start,end,_single_origin_ns=origin,source=source)
        if (not data or len(updated['runs'])!=1 or
                updated['actualStartAt']!=coverage['actualStartAt'] or
                updated['sampleCount']!=coverage['sampleCount']+extra or
                updated['gaps']!=coverage['gaps'][:-1]):
            return first
        updated['tailExtension']={'originBasis':'original selected run, unchanged',
                                  'priorEndAt':coverage['actualEndAt'],
                                  'addedSamples':extra,'priorWavSha256':coverage['sha256']}
        return data,updated
    except (OSError,ValueError,KeyError,TypeError):
        return first

def select_clip(state,*,sources=None,start_at=None,end_at=None,duration_seconds=None,region=None,world_region=None,microphone=False,window_info=None,live_tail=False,audio_source='pc-mic'):
    state=Path(state);now=time.time()
    if duration_seconds is not None:
        if start_at is not None or end_at is not None:raise ValueError('trailing duration or explicit bounds, not both')
        d=float(duration_seconds);end=now;start=end-d
    else:
        start=stamp(start_at);end=stamp(end_at)
        if start is None or end is None:raise ValueError('explicit start and end required')
        d=end-start
    from sensor_archive import retention
    retained=retention(state,AUDIO_RETENTION if microphone and not sources and world_region is None else RETENTION)
    if window_info is not None:
        from clip_window import window
        window_info.update(window(start,end,now,video=bool(sources) or world_region is not None,
                                  audio=microphone,video_seconds=retention(state,RETENTION),audio_seconds=retention(state,AUDIO_RETENTION)),
                           validDuration=1<=d<=MAX_SECONDS,futureEnd=end>now+.25)
    if not 1<=d<=MAX_SECONDS or end>now+.25 or start<now-retained:raise ValueError('clip window outside retained local range')
    if region is not None and world_region is not None:raise ValueError('camera region or world region, not both')
    # A microphone-only read does not require access to camera metadata.
    registry=set()
    if sources or world_region is not None:
        room=read(state/'station-room.json');registry={x['id'] for x in room['cameras']}
        if world_region is None:
            from browser_sensor_registry import ids as browser_ids
            registry.update(browser_ids(state,'camera'))
    from browser_sensor_registry import ids as external_ids
    external_camera_ids=set(external_ids(state,'camera'))
    if sources is None:sources=sorted(registry) if world_region is not None else []
    if not isinstance(sources,list) or len(sources)!=len(set(sources)) or any(s not in registry for s in sources):raise ValueError('unknown/duplicate source')
    if not sources and not microphone:raise ValueError('camera or microphone required')
    if region is not None and len(sources)!=1:raise ValueError('image-local crop requires one source')
    selected=[];coverage=[];excluded=[]
    for src in sources:
        frames=samples(state,src,start,end,'video-frame');times=[]
        original_count=len(frames);native_count=0
        # Historical world projection requires exact registration, unavailable
        # from native transport bytes alone. For ordinary camera clips/2D region
        # crops, fill only sample holes, not already valid retained JPEGs.
        if world_region is None and end<now-RETENTION and src not in external_camera_ids:
            sampled_times=sorted(x[0] for x in frames)
            missing=[];cursor=start
            for t in sampled_times+[end]:
                if t-cursor>1.5:missing.append((cursor,t))
                cursor=t
            if missing:
                from native_video_replay import native_frames
                for lo,hi in missing:
                    recovered=native_frames(state,src,lo,hi,sample_hz=2)
                    recovered=[x for x in recovered if all(abs(x[0]-at)>.001 for at in sampled_times)]
                    frames.extend(recovered);native_count+=len(recovered)
                frames.sort(key=lambda x:x[0])

        for at,m,raw in frames:
            v={k:x for k,x in m.items() if k!='historicalCalibration'};v['parentSha256']=m['sha256'];b=raw
            crop_region=region
            if world_region is not None:
                c=m.get('historicalCalibration')
                if not c or not m.get('worldGeometryEligible'):excluded.append({'source':src,'observedAt':m['observedAt'],'reason':'exact historical lens/calibration unavailable'});continue
                plan=sphere_crop(world_region['point'],world_region['radius'],c['registration'],np.asarray(c['mapBasis']),require_center=True)
                crop_region=plan.get('region')
                if crop_region is None:excluded.append({'source':src,'observedAt':m['observedAt'],'reason':plan.get('intersection')});continue
                v['staticWorldProjection']={'point':world_region['point'],'radius':world_region['radius'],'units':c['units'],'mapTransformSha256':c['mapTransformSha256'],'registrationGeneration':m['registrationGeneration'],'registrationSha256':c['registrationSha256'],'lensEpoch':c['lensEpoch'],'alignment':c['alignment'],'geometryStatus':'exact historical camera calibration','visibility':'target center is in calibrated image; occlusion unknown','centerNormalized':plan.get('centerNormalized'),'centerInCalibratedImage':True}
            if crop_region is not None:v,b=image_region(v,b,crop_region,measure=world_region is None)
            selected.append((v,b));times.append(at)
        # Sampling is timestamped; report actual sample rate and preserve missing intervals.
        gaps=[];cursor=start
        for t in times:
            if t-cursor>1.5:gaps.append([iso(cursor),iso(t)])
            cursor=t
        if end-cursor>1.5:gaps.append([iso(cursor),iso(end)])
        coverage.append({'source':src,'sampleCount':len(times),'originalSampledFrames':original_count,'nativeReplayDerivedFrames':native_count,'firstObservedAt':iso(times[0]) if times else None,'lastObservedAt':iso(times[-1]) if times else None,'gaps':gaps,'status':'unavailable' if not times else 'partial' if gaps else 'sampled','actualMeanSampleFps':(len(times)-1)/(times[-1]-times[0]) if len(times)>1 and times[-1]>times[0] else None,'actualSampleTimes':[iso(x) for x in times]})
    selected.sort(key=lambda x:stamp(x[0]['observedAt']))
    aw,ac=_microphone_window(state,start,end,live_tail or duration_seconds is not None,audio_source) if microphone else (None,None)
    if not selected and aw is None:raise RuntimeError('requested local clip samples unavailable')
    receipts=[v for v,_ in selected]
    identity=digest(canonical({'requested':[iso(start),iso(end)],'frames':receipts,'audio':ac}).encode())
    rec={'schema':1,'source':'local-clip','sources':sources+([audio_source] if microphone else []),'observedAt':max([v['observedAt'] for v in receipts]+([ac['actualEndAt']] if aw is not None else [])),'frameVersion':'local-clip:'+identity,'sha256':identity,'mode':'timestamped local sensor clip','requestedRange':{'startAt':iso(start),'endAt':iso(end),'durationSeconds':d},'videoCoverage':coverage,'audioCoverage':ac,'views':receipts,'excluded':excluded,'timeBasis':'sampled frames use original decoded receiver arrival; native replay frames use original presentation packet datagram receive UTC and source PTS; audio PC callback timestamps; cross-sensor exposure synchronization not established','note':'Observed frames only, no synthesized frames/silence. Audio returns longest contiguous actual run; gaps explicit. No raw bytes in receipt.'}
    if world_region is not None:rec['worldRegion']=world_region
    return rec,selected,aw
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',type=Path,required=True);p.add_argument('--collect',action='store_true',required=True);a=p.parse_args();collect(a.state)






