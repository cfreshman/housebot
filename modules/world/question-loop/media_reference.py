"""Exact Housebot historical clip binding. Never acquires, stores or renews media.

Use bind() with an explicitly authorized reference list. descriptor() is media-free.
materialize() is for the trusted in-process adapter only. Never serialize its bytes.
"""
from collections import OrderedDict,defaultdict
from contextlib import closing
from dataclasses import dataclass,field
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import struct
import time
import wave

import sensory_workspace as workspace
from sample_lineage import recorded,us

AUDIO_US=3_600_000_000
VIDEO_US=30_000_000

class MediaUnavailable(ValueError):
    """Descriptors remain valid even when the exact bytes are unavailable."""

def _check(ok):
    if not ok:
        raise MediaUnavailable('exact media unavailable or expired')

def _scope(allowed):
    grant=allowed() if callable(allowed) else allowed
    if not isinstance(grant,(list,tuple,set)) or not all(isinstance(x,str) and x for x in grant):
        raise ValueError('explicit current source scope required')
    return set(grant)

def _artifact(c,key,allowed,asof,known_at):
    item=workspace._artifact(c,key,allowed,asof,known_at)
    # The workspace hashes immutable descriptors before adding ID/evidence edges.
    core={k:v for k,v in item.items() if k not in ('artifactId','recordedAt','geometryId','evidenceIds')}
    _check(item['artifactId']==workspace._sha(core))
    return item

def _timeline(state,items,times,video_times,audio,asof,known_at):
    # Retrieve only the original request clock and coverage, never a model reply.
    request=None
    coverage={}
    path=Path(state).parent/'research/knowledge-ledger-stage/knowledge-live-candidate.sqlite'
    if path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('PRAGMA query_only=ON')
            for eid in dict.fromkeys(v for i in items for v in i['evidenceIds']):
                row=db.execute("""SELECT json_extract(metadata,'$.frame.requestedRange'),
                    coalesce(json_extract(metadata,'$.frame.videoCoverage'),json_extract(metadata,'$.videoCoverage'))
                    FROM evidence WHERE id=? AND observed_at<=? AND recorded_at<=?""",
                    (eid,workspace._at(asof),workspace._at(known_at))).fetchone()
                if not row:continue
                if row[0]:
                    other=json.loads(row[0])
                    _check(request is None or request==other)
                    request=other
                for v in json.loads(row[1] or '[]'):
                    src=v.get('source')
                    if src in video_times:
                        _check([us(t) for t in v['actualSampleTimes']]==[us(t) for t in video_times[src]])
                        coverage[src]=v
    if audio and audio.get('requestedStart') and audio.get('requestedEnd'):
        left,right=audio['requestedStart'],audio['requestedEnd']
        if request:
            _check(us(left)==us(request['startAt']) and us(right)==us(request['endAt']))
        else:
            request=dict(startAt=left,endAt=right,durationSeconds=(us(right)-us(left))/1e6)
    if not request:
        left,right=min(times,key=us),max(times,key=us)
        request=dict(startAt=left,endAt=right,durationSeconds=(us(right)-us(left))/1e6,
                     basis='Selected sample bounds only. Original request bounds unavailable.')
    _check(all(us(request['startAt'])<=us(t)<=us(request['endAt']) for t in times))
    for src,stamps in video_times.items():
        if src in coverage:continue
        delta=(us(stamps[-1])-us(stamps[0]))/1e6
        # Same gap convention as local_clip_broker.select_clip. Preserve every timestamp.
        edges=[request['startAt'],*stamps,request['endAt']]
        gaps=[[a,b] for a,b in zip(edges,edges[1:]) if us(b)-us(a)>1_500_000]
        coverage[src]=dict(source=src,sampleCount=len(stamps),firstObservedAt=stamps[0],
            lastObservedAt=stamps[-1],actualSampleTimes=stamps,
            actualMeanSampleFps=(len(stamps)-1)/delta if delta>0 else None,
            gaps=gaps,status='partial' if gaps else 'sampled')
    return request,[coverage[k] for k in video_times]

@dataclass
class Binding:
    state:Path
    frame:dict
    authorized:object=field(repr=False)
    expiry_us:int
    cutoff_ns:int

    def check(self):
        workspace._scope(self.frame['sources'],_scope(self.authorized))
        _check(time.time_ns()//1000<self.expiry_us and time.monotonic_ns()<self.cutoff_ns)

    def descriptor(self):
        workspace._scope(self.frame['sources'],_scope(self.authorized))
        expired=time.time_ns()//1000>=self.expiry_us or time.monotonic_ns()>=self.cutoff_ns
        return dict(newObservation=False,status='descriptor-only',available=True,
            mediaEligibility='expired' if expired else 'requires exact ring verification',
            observedAt=self.frame['observedAt'],sources=self.frame['sources'],
            references=self.frame['referenceInputs'],requestedRange=self.frame['requestedRange'],
            videoCoverage=self.frame['videoCoverage'],audioCoverage=self.frame['audioCoverage'],
            timeBasis=self.frame['timeBasis'])

    def materialize(self):
        """Original metadata and bytes for one operation. Recheck at every handoff."""
        self.check()
        images=_images(self) if self.frame['views'] else []
        audio=_wav(self) if self.frame['audioCoverage'] else None
        self.check()
        return dict(self.frame),images,audio

def _plan(c,state,items,allowed,asof,known_at):
    from sensor_archive import retention
    sources=[];parents=[];times=[];views=[];video_times=OrderedDict()
    group_scope=_scope(allowed)
    audio=None;deadlines=[]
    for item in items:
        src=item['source']
        _check(src and item['sources']==[src] and src not in sources)
        sources.append(src);parents.append(item['artifactId'])
        interval=item['interval']
        _check(us(interval['endAt'])==us(item['observedAt']))
        if item['kind']=='audio':
            _check(audio is None)
            audio=item['payload']['coverage']
            _check((audio['source'],audio['sampleCount'],audio['sampleRate'],audio['sha256'])==
                   (src,item['sampleCount'],item['sampleRate'],item['sampleSha256']))
            _check(interval=={'startAt':audio['actualStartAt'],'endAt':audio['actualEndAt']})
            _check(us(audio['actualStartAt'])<us(audio['actualEndAt']))
            times.extend([audio['actualStartAt'],audio['actualEndAt']])
            deadlines.append(us(audio['actualStartAt'])+int(retention(state,AUDIO_US/1e6)*1e6))
        else:
            stamps=item['payload']['samples']
            children=item['derivedFrom']
            _check(stamps and len(stamps)==len(children)==item['frameCount'])
            _check(all(us(b)>us(a) for a,b in zip(stamps,stamps[1:])))
            _check(interval=={'startAt':stamps[0],'endAt':stamps[-1]})
            for child,t in zip(children,stamps):
                image=_artifact(c,child,group_scope,asof,known_at)
                _check(image['kind']=='image' and image['senseRequestId']==item['senseRequestId'])
                v=image['payload']['view']
                _check(image['source']==src==v['source'] and t==image['observedAt']==v['observedAt'])
                _check(image['sampleSha256']==v['sha256'] and
                       image['parentSha256']==(v.get('parentSha256') or v['sha256']))
                _check(workspace.sensor_view(v)=={k:image[k] for k in workspace.sensor_view(v)})
                views.append((int(image['slot']),v))
            video_times[src]=stamps
            times.extend(stamps)
            deadlines.append(us(stamps[0])+int(retention(state,VIDEO_US/1e6)*1e6))
    _check(len(set(i for i,_ in views))==len(views))
    ordered=[v for _,v in sorted(views,key=lambda x:(us(x[1]['observedAt']),x[0]))]
    request,coverage=_timeline(state,items,times,video_times,audio,asof,known_at)
    info=dict(senseRequestId=items[0]['senseRequestId'],artifactIds=parents,sources=sources,
              derived=False,format='original',kind='historical-clip',retainMedia=False)
    # Deliberately omit references/views here: workspace registration must not
    # populate its separate longer-lived still-image store for this replay.
    ident=workspace._sha(info)
    frame=dict(schema=1,source='local-clip',sources=sources,observedAt=max(times,key=us),
          frameVersion='referenced-clip:'+ident,sha256=ident,mode='exact historical samples',
          referenceInputs=info,views=ordered,videoCoverage=coverage,audioCoverage=audio,
          requestedRange=request,excluded=[],newObservation=False,
          timeBasis='Original decoded camera arrival and nominal microphone callback clock. '
                    'No synchronized exposure, sound attribution or new capture.')
    deadline=min(deadlines)
    workspace._scope(sources,_scope(allowed))
    return Binding(Path(state),frame,allowed,deadline,
                   time.monotonic_ns()+max(0,deadline*1000-time.time_ns()))

def bind(state,references,*,allowed_sources,asof=None,known_at=None):
    """Return one Binding per immutable acquisition. None denotes the normal still/structured route.

    The host supplies a current grant list or a trusted reauthorization callback.
    Explicit format='original' is required to hand bytes to an adapter.
    """
    if not isinstance(references,list) or not references:raise ValueError('references required')
    grouped=OrderedDict();other=False
    granted=_scope(allowed_sources)
    with workspace.connection(state) as c:
        c.execute('BEGIN')
        for ref in references:
            if not isinstance(ref,dict) or ref.get('format')!='original':
                other=True;continue
            # An exact historical still can predate the timed workspace catalog.
            # Only the scoped legacy resolver may authorize its archived bytes.
            if set(ref) in ({'format','artifactId'},{'format','senseRequestId'}):
                from legacy_reference import prior
                key=ref.get('artifactId') or ref.get('senseRequestId')
                if prior(state,None,key,granted,asof,known_at,group='senseRequestId' in ref):
                    other=True;continue
            if set(ref)=={'format','artifactId'}:
                items=[_artifact(c,ref['artifactId'],granted,asof,known_at)]
            elif set(ref)=={'format','senseRequestId'}:
                req=workspace._request(c,ref['senseRequestId'],granted,asof,known_at)
                items=[_artifact(c,key,granted,asof,known_at) for key in req['artifactIds']]
                _check(all(item['senseRequestId']==req['senseRequestId'] for item in items))
            else:
                other=True;continue
            media=[v for v in items if v['kind'] in ('audio','video')]
            if not media:
                other=True;continue
            for item in media:
                group=grouped.setdefault(item['senseRequestId'],OrderedDict())
                group[item['artifactId']]=item
        if not grouped:return None
        if other:raise ValueError('mixed clip and other references require separate bindings')
        return [_plan(c,state,list(group.values()),allowed_sources,asof,known_at)
                for group in grouped.values()]

def _wav(binding):
    """Read only the recorded slot keys; never infer content from the requested clock range."""
    import local_clip_broker as ring
    coverage=binding.frame['audioCoverage']
    ref=recorded(coverage)
    _check(ref and ring.RATE==16000 and ring.WINDOW==15600)
    binding.check()
    blocks=[]
    previous=None
    cursor=0
    for i,(end,sha,offset) in enumerate(ref.anchors):
        binding.check()
        target=end/1e6
        candidates=ring.samples(binding.state,ref.source,target-.000001,target+.000001,'audio-window')
        matches=[x for x in candidates if us(x[1]['observedAt'])==end and x[1]['sha256']==sha]
        _check(len(matches)==1)
        window=matches[0];_,meta,raw=window
        _check(meta['source']==ref.source and meta['mediaType']=='audio-window')
        _check(meta['sampleRate']==ring.RATE and meta['sampleCount']==ring.WINDOW and
               meta['channels']==1 and meta['sampleFormat']=='s16le')
        _check(us(meta['endAt'])==end and us(meta['startAt'])==end-975000 and ring.digest(raw)==sha)
        if previous:
            stride,_=ring._audio_join(previous,window)
            _check(stride==offset-ref.anchors[i-1][2])
        previous=window
        next_offset=ref.anchors[i+1][2] if i+1<len(ref.anchors) else offset+ring.WINDOW
        left,right=max(0,offset),min(ref.count,next_offset)
        if right>left:
            _check(cursor==left and right<=offset+ring.WINDOW)
            blocks.append(raw[2*(left-offset):2*(right-offset)])
            cursor=right
    _check(cursor==ref.count)
    buf=io.BytesIO()
    with wave.open(buf,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(ring.RATE)
        w.writeframes(b''.join(blocks))
    data=buf.getvalue()
    _check(ring.digest(data)==ref.wav_sha)
    return data

def _images(binding):
    """Hash-verified exact retained source frames; no fresh frame or current calibration."""
    import local_clip_broker as ring
    import camera_replay
    import native_reopen
    results=[];parents={};missing=[];native=[]
    for view in binding.frame['views']:
        binding.check()
        if native_reopen.native(view):
            native.append(view)
            continue
        target=us(view['observedAt'])/1e6
        parent=view.get('parentSha256') or view['sha256']
        matches=[(m,raw) for _,m,raw in ring.samples(binding.state,view['source'],target-.000001,target+.000001,'video-frame')
                 if us(m['observedAt'])==us(view['observedAt']) and m['sha256']==parent]
        if len(matches)==1:parents[camera_replay.identity(view)]=matches[0]
        elif not matches:missing.append(view)
        else:raise MediaUnavailable('ambiguous recorded camera frame')
    if missing:
        binding.check()
        parents.update(camera_replay.recover(binding.state,missing,_scope(binding.authorized)))
    native_parents={}
    if native:
        binding.check()
        native_parents=native_reopen.recover(binding.state,native,_scope(binding.authorized))
    for view in binding.frame['views']:
        binding.check()
        key=camera_replay.identity(view)
        originals=native_parents if native_reopen.native(view)else parents
        _check(key in originals)
        meta,raw=originals[key]
        if native_reopen.native(view):_check(native_reopen.compatible(view,meta))
        _check(meta['source']==view['source'] and meta['mediaType']=='video-frame')
        _check(meta.get('captureClock')==view.get('captureClock') and meta.get('lensEpoch')==view.get('lensEpoch'))
        region=view.get('region')
        if region is not None:
            made,raw=ring.image_region(meta,raw,region['requested'])
            _check(made['region']['pixelBounds']==region['pixelBounds'] and made['region']['parentSize']==region['parentSize'])
        else:
            _check((meta['width'],meta['height'])==(view['width'],view['height']))
        _check(ring.digest(raw)==view['sha256'])
        results.append((view,raw))
    _check(results)
    return results
