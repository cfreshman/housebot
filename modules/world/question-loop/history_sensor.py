"""Physical evidence index over existing authorized observations. No capture or attribution."""
from pathlib import Path
from contextlib import closing
from collections import Counter,defaultdict
from bisect import bisect_left
from datetime import datetime,timezone
import math,time,sqlite3,json,hashlib
import sensory_workspace as sw
import sample_lineage as sl
from microphone_registry import source_ids

def seconds(t):
    if not isinstance(t,str):raise ValueError('date with timezone required')
    d=datetime.fromisoformat(t.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('timezone required')
    return d.timestamp()
def when(t):return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec='microseconds')
def ro(path):
    c=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=2)
    c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=on');c.execute('BEGIN')
    return c
def source_mic(state):
    try:
        marker=json.loads((Path(state)/'audio-events.json').read_bytes())
        if marker.get('rawAudioRetained') and marker.get('schema')==1:return marker['source']
    except (OSError,KeyError,ValueError):pass
def bounds(state,args,allowed):
    t=args.get('timeRange');ref=args.get('artifactId') or args.get('senseRequestId')
    if sum(bool(args.get(k))for k in ('timeRange','artifactId','senseRequestId'))>1:raise ValueError('select one interval')
    via=[]
    if ref:
        selector={k:args[k] for k in ('artifactId','senseRequestId')if k in args}
        req,items=sw._selected(state,selector,allowed)
        doc=req or items[0];via=doc['sources']
        interval=doc.get('interval')or{}
        a=seconds(interval.get('startAt',doc['observedAt']));b=seconds(interval.get('endAt',doc['observedAt']))
        if b==a or (args.get('kind')=='time-union' and any(i['kind']in ('video','image')and seconds(i['observedAt'])==b for i in items)):
            b+=.000001
    elif t is None or set(t)=={'durationSeconds'}:
        b=time.time();a=b-float(t['durationSeconds']if t is not None else 30)
    elif set(t)=={'startAt','endAt'}:
        a,b=seconds(t['startAt']),seconds(t['endAt'])
    elif set(t)=={'at'}:
        a=seconds(t['at']);b=a+.000001
    else:raise ValueError('select one interval')
    pad=float(args.get('marginSeconds',0))
    if not (math.isfinite(a+b+pad)and a<b and pad>=0):raise ValueError('invalid observation window')
    return seconds(when(a-pad)),seconds(when(b+pad)),via
def overlap(a,b,start,end):
    return start<=a<end if a==b else (a<end and b>start)
def interval(item):
    iv=item.get('interval')or{}
    a=seconds(iv.get('startAt',item['observedAt']))
    return a,seconds(iv.get('endAt',item['observedAt']))
def status_for_audio(state,start,end,known,source='pc-mic'):
    from sound_catalog import shifts,spans
    from dataclasses import replace
    left=max(start,time.time()-shifts.ring.AUDIO_RETENTION)
    rr=[replace(r,sound=None)for r in shifts.runs(state,left,min(end,time.time()),known,source)]if left<min(end,time.time())else []
    return spans(rr,shifts.ring._audio_ns(start),shifts.ring._audio_ns(end))
def summary_of_instants(instants,start,end):
    stamps=sorted(set(instants))
    if not stamps:return dict(exposures=0,longestIntervalWithoutSampleSeconds=round(end-start,6))
    edges=[start,*stamps,end];i=max(range(len(edges)-1),key=lambda j:edges[j+1]-edges[j])
    return dict(exposures=len(stamps),first=when(stamps[0]),last=when(stamps[-1]),
            longestIntervalWithoutSampleSeconds=round(edges[i+1]-edges[i],6),largestGap=[when(edges[i]),when(edges[i+1])])
def pose_summary(state,name,start,end):
    file=Path(state)/'observations.sqlite'
    if not file.exists():return dict(available=False),[]
    with closing(ro(file))as c:
        rows=c.execute("select id,observed_at from observations where source=? and kind='pose' and observed_at>=? and observed_at<? order by observed_at,id",(name,when(start-0.000001),when(end+0.000001)))
        # Offsets represent point samples. No interval padding, person-count or occupancy claim.
        values=[(seconds(t),idx) for idx,t in rows if start<=seconds(t)<end]
    info=summary_of_instants((t for t,_ in values),start,end)
    if values:info.update(firstObservationId=values[0][1],lastObservationId=values[-1][1])
    return info,values
def in_ranges(t,segments):
    return any(a<=t<b for a,b in segments)
def keep_frames(state,names,start,end):
    import local_clip_broker as ring
    t0=max(start,time.time()-ring.RETENTION)
    if t0>=end:return {}
    return {src:[m for at,m,_ in ring.samples(state,src,t0,end,'video-frame')if t0<=at<end]for src in names}
def range_info(audio):
    return [(seconds(x['startAt']),seconds(x['endAt'])) for x in audio.get('intervals',[])]
def retained(state,row,allowed):
    # Revalidate original bytes for the displayed page only. Never send them to this caller.
    try:
        aid=row.get('artifactId')
        if not aid:return False
        if row['kind']=='image':
            with sw.connection(state)as c:
                item=sw._artifact(c,aid,allowed)
                _,b=sw._load(c,item,allowed,state=state)
                return bool(b)
        if row['kind']in ('audio','video'):
            import media_reference
            bound=media_reference.bind(state,[dict(artifactId=aid,format='original')],allowed_sources=allowed)
            if not bound or len(bound)!=1:return False
            bound[0].materialize()
            return True
    except (OSError,KeyError,TypeError,ValueError,AttributeError,IndexError,sqlite3.Error):pass
    return False

def load_rows(state,db,allowed,names,start,end,known):
    """Active typed records and older stored media receipts. Collapse duplicate physical frames."""
    rows=[];requests=set();covered=set()
    with sw.connection(state)as c:
        for r in c.execute("select id,doc,sha from artifacts where json_extract(doc,'$.kind') in ('audio','image','video','mask','box','appearance-change','appearance-followup','sound-change','timeline','pose') order by rowid"):
            raw=json.loads(r['doc']);a,b=interval(raw)
            if not overlap(a,b,start,end)or seconds(raw['recordedAt'])>known:continue
            if not raw.get('sources')or not set(raw['sources']).issubset(names):continue
            try:item=sw._artifact(c,r['id'],allowed,known_at=known)
            except (ValueError,KeyError,TypeError):continue
            kind=item['kind'];p=item.get('payload')or{};src=item['sources']
            if kind=='image'and (p.get('view',{}).get('annotated')or (p.get('view',{}).get('derivation')or{}).get('format')in('map','graph','overlay')):continue
            record=dict(kind=kind,sources=src,observedAt=item['observedAt'],recordedAt=item['recordedAt'],artifactId=item['artifactId'],
                        senseRequestId=item['senseRequestId'],evidenceIds=item.get('evidenceIds',[]))
            if item.get('interval'):record['interval']=item['interval']
            if kind=='image':
                v=p.get('view')or{}
                record.update(bounds=item['bounds'],parentSize=item['parentSize'],parentSha256=item['parentSha256'],
                    lensEpoch=v.get('lensEpoch'),registrationGeneration=v.get('registrationGeneration')or(v.get('lensContext')or{}).get('cameraRegistrationGeneration'),
                    alignment=(v.get('rayAlignment')or{}).get('status','unknown'))
            if kind=='video':
                used=[t for t in p.get('samples',[])if start<=seconds(t)<end]
                if not used:continue
                record.update(samplesInInterval=len(used),firstSample=used[0],lastSample=used[-1])
            if kind=='audio':record['sampleCount']=item.get('sampleCount')
            if kind=='mask'or kind=='box':record.update(geometryId=item.get('geometryId'),bounds=item.get('bounds'))
            if kind in ('image','audio','video'):covered.update(record['evidenceIds'])
            requests.add(item['senseRequestId'])
            rows.append(record)
    if db:
        with closing(ro(db))as c:
            # Use stored original metadata, not the text of an interpretation. A bookmarked
            # clip can start earlier than its last sample, so never filter by end alone.
            links=c.execute("""SELECT id,observed_at,recorded_at,source_kind,source_id,metadata
                FROM evidence WHERE source_kind IN ('local-scene-description','decision_evidence')
                AND recorded_at<=? AND observed_at>=? ORDER BY observed_at""",(known,start))
            for link in links:
                if link['id']in covered or link['source_id']in requests or link['id']in requests:continue
                data=json.loads(link['metadata']);view=data.get('frame')or data
                if link['observed_at']>=end and not(view.get('audioCoverage')or view.get('views')):continue
                views=view.get('views') or ([view] if view.get('width') and view.get('height')else [])
                ac=view.get('audioCoverage')or{}
                allsrc={v.get('source')for v in views}|({ac.get('source')}if ac.get('sampleCount')else set())
                if not allsrc or not allsrc.issubset(names):continue
                samples=[v for v in views if v.get('observedAt') and start<=seconds(v['observedAt'])<end]
                spoken=bool(ac.get('sampleCount')and overlap(seconds(ac['actualStartAt']),seconds(ac['actualEndAt']),start,end))
                if not samples and not spoken:continue
                rid=link['source_id'] if link['source_kind']=='decision_evidence' else link['id']
                rows.append(dict(kind='earlier-receipt',sources=sorted(allsrc),observedAt=when(link['observed_at']),recordedAt=when(link['recorded_at']),
                       evidenceIds=[link['id']],senseRequestId=rid,samplesInInterval=len(samples),microphoneOverlap=spoken))
    return sorted(rows,key=lambda x:(seconds(x['observedAt']),x.get('artifactId')or x['senseRequestId']),reverse=True)

def archive_report(state,source,media,start,end):
    from sensor_archive import metadata,policy
    if policy(state) is None:return None
    first=last=None;total=0;largest=(0,start,start);covered=0.;cursor=start;first_start=None
    from camera_history_index import stamps
    for t,m in (stamps(state,source,start,end) if media=='video-frame' else metadata(state,source,start,end,media)):
        if media=='audio-window':
            left=max(start,seconds(m['startAt']));right=min(end,t)
            if right<=left:continue
            if first_start is None:first_start=left
            if left>cursor:largest=max(largest,(left-cursor,cursor,left))
            covered+=max(0,right-max(cursor,left));cursor=max(cursor,right)
        else:
            if t==last:continue
            prior=start if last is None else last
            largest=max(largest,(t-prior,prior,t))
        if first is None:first=t
        last=t;total+=1
    tail=cursor if media=='audio-window' else (last if last is not None else start)
    largest=max(largest,(end-tail,tail,end))
    result=dict(retentionSeconds=604800,indexedSamples=total,first=when(first)if first is not None else None,
           last=when(last)if last is not None else None,largestGap=[when(largest[1]),when(largest[2])],
           largestGapSeconds=round(largest[0],6),basis='Archive index metadata; actual media is hash-verified only upon replay.')
    if media=='video-frame':result['basis']='Receiver timestamps in the archive index. Original media and provenance require replay.'
    if media=='audio-window':result.update(indexedWindowCoverageSeconds=round(covered,6),firstWindowStartAt=when(first_start)if first_start is not None else None,timeMeaning='first/last are overlapping callback end timestamps, may cross requested end; coverage is clipped to requested interval.')
    return result

def source_report(state,records,cams,mic,start,end,known,audio_sources=None):
    rolling=keep_frames(state,cams,start,end);report=[]
    spans={};filed={}
    channels=list(dict.fromkeys(([mic]if mic else [])+list(audio_sources or [])))
    def indexed(pairs):
        merged=[]
        for a,b in sorted(pairs):
            if b<=a:continue
            if merged and a<=merged[-1][1]:merged[-1][1]=max(merged[-1][1],b)
            else:merged.append([a,b])
        return [x for x,y in merged],[y for x,y in merged]
    def inside(times,ranges):
        from bisect import bisect_right
        l,r=ranges
        return sum(bisect_right(l,t)>bisect_right(r,t)for t in times)
    def classify(times):
        details={src:dict(withRetainedSound=inside(times,spans[src]),withinEarlierSoundReceipt=inside(times,filed[src]))for src in channels}
        return dict(**details.get(mic,{}),comparedMicrophone=mic,byChannel=details)
    for src in channels:
        audio=status_for_audio(state,start,end,known,src)
        spans[src]=indexed(range_info(audio))
        selected=[interval(x)for x in records if x['kind']=='audio'and src in x['sources']]
        filed[src]=indexed(selected)
        report.append(dict(source=src,modality='microphone',raw=audio,storedAudioReferences=len(selected),
                           archive=archive_report(state,src,'audio-window',start,end)))
    for name in cams:
        poses,stamps=pose_summary(state,name,start,end)
        bytes0=rolling.get(name,[])
        ts=sorted(set(seconds(v['observedAt']) for v in bytes0))
        originals=[x for x in records if x['kind']=='image'and x['sources']==[name]]
        ids=sorted(set((seconds(r['observedAt']),r['parentSha256']) for r in originals))
        history=summary_of_instants([x for x,_ in ids],start,end)
        raw=summary_of_instants(ts,start,end)
        if ts:
            import local_clip_broker as ring
            raw.update(expiresFrom=when(ts[0]+ring.RETENTION))
        if channels:
            raw.update(**classify(ts))
            history.update(**classify([a for a,b in ids]))
            poses.update(**classify([a for a,b in stamps]))
        info=dict(source=name,modality='camera',raw=raw,storedImageTimes=history,poseSamples=poses,archive=archive_report(state,name,'video-frame',start,end))
        from camera_availability import describe
        evidence=describe(state,name,info,stamps,start,end,known)
        if evidence:info['sampleGapEvidence']=evidence
        info['viewGenerations']=sorted({r['registrationGeneration']for r in originals if r['registrationGeneration']})
        try:
            from source_continuity import incidents
            status=incidents(state,name,start,end,known)
            if status is not None:info['sourceDelivery']=status
        except (OSError,ValueError,TypeError,AttributeError):
            info['sourceDelivery']={'status':'unavailable'}
        report.append(info)
    return report

def page(rows,base,kind,start,end,known,offset,limit,args):
    selected=rows[offset:offset+limit]
    result={**base,'kind':kind,'window':dict(startAt=when(start),endAt=when(end)),'knownAt':when(known),
            'offset':offset,'total':len(rows),'result':selected}
    if offset+len(selected)<len(rows):
        result['nextPage']={k:v for k,v in args.items() if k not in ('artifactId','senseRequestId','timeRange','marginSeconds','operation')}
        result['nextPage'].update(kind=kind,timeRange=result['window'],knownAt=when(known),offset=offset+len(selected),limit=limit)
    return result
def footage(state,db,src,views,allowed):
    """Save measurement pointers only. A later replay must validate each original slot."""
    import media_reference as media
    sw._scope([src],allowed)
    selected=[]
    for view in views:
        v={k:x for k,x in view.items() if k!='historicalCalibration'}
        if v.get('region'):
            if not v.get('parentSha256'):raise ValueError('crop needs an exact parent')
        else:v.setdefault('parentSha256',v['sha256'])
        if v.get('source')!=src:raise ValueError('unexpected camera source')
        selected.append(v)
    stamps=[v['observedAt']for v in selected]
    if not all(seconds(a)<seconds(b) for a,b in zip(stamps,stamps[1:])):raise ValueError('ambiguous samples')
    left=stamps[0];end=stamps[-1];interval0=dict(startAt=left,endAt=end)
    rid=sw._sha(['retained-camera-measurements-1',src,selected])
    req=sw.envelope('sense_history',rid,[src],end,interval=interval0)
    with sw.connection(state,True)as c:
        frames=[sw.image_artifact(c,req,v,n) for n,v in enumerate(selected)]
        video=sw.add(c,req,'video','sampled',dict(samples=stamps),source=src,interval=interval0,observed_at=end,
                parents=[f['artifactId']for f in frames],frameCount=len(frames),basis='Decoded camera samples. No intervening image implied.')
        req['observations']=[sw.compact(video)]
        req['evidenceIds']=video['evidenceIds']
        sw.finish(c,req,'Original camera sample addresses only. Video buffer expiration is unchanged.')
    if db:sw._new_evidence(db,state,[video],allowed)
    observed=sum(1 for v in selected if v.get('registrationGeneration'))
    from video_clocks import delivery
    return dict(kind='video',source=src,interval=interval0,samples=len(frames),samplesWithRegistration=observed,deliveryTiming=delivery(selected),
        registrationUnreported=len(frames)-observed,senseRequestId=rid,
        artifactId=video['artifactId'],evidenceIds=video['evidenceIds'],original=dict(artifactId=video['artifactId'],format='original'))
def sound_clip(state,db,src,info,allowed):
    sw._scope([src],allowed)
    if info.get('source')!=src:raise ValueError('unexpected microphone source')
    rid=sw._sha(['retained-sound-measurements-1',src,info])
    span=dict(startAt=info['actualStartAt'],endAt=info['actualEndAt'])
    req=sw.envelope('sense_history',rid,[src],span['endAt'],interval=span)
    with sw.connection(state,True)as c:
        audio=sw.add(c,req,'audio','sampled',dict(coverage=info),source=src,interval=span,
          sampleRate=info['sampleRate'],sampleCount=info['sampleCount'],sampleSha256=info['sha256'],
          basis='A continuous run of measured samples in the rolling microphone buffer.')
        req['observations']=[sw.compact(audio)];req['evidenceIds']=audio['evidenceIds']
        sw.finish(c,req,'Original microphone sample addresses only. Audio buffer expiration is unchanged.')
    if db:sw._new_evidence(db,state,[audio],allowed)
    return dict(kind='audio',source=src,interval=span,samples=info['sampleCount'],senseRequestId=rid,
        artifactId=audio['artifactId'],evidenceIds=audio['evidenceIds'],original=dict(artifactId=audio['artifactId'],format='original'))

def chunks(state,cams,mic,start,end,known):
    import local_clip_broker as ring
    output=[]
    for name,views in keep_frames(state,cams,start,end).items():
        group=[];registration=None
        for v in views:
            t=seconds(v['observedAt'])
            generation=v.get('registrationGeneration')
            clock=v.get('captureClock')or{}
            before=(group[-1].get('captureClock')or{}) if group else {}
            if group and (t-seconds(group[0]['observedAt'])>=ring.MAX_SECONDS or
                         t-seconds(group[-1]['observedAt'])>1.5 or
                         t<=seconds(group[-1]['observedAt']) or
                         any(clock.get(k)!=before.get(k) for k in ('transportEpoch','decoderEpoch','streamEpoch')) or
                         (generation and registration and generation!=registration) or
                         v.get('lensEpoch')!=group[-1].get('lensEpoch')):
                output.append((seconds(group[0]['observedAt']),name,'video',group))
                group=[];registration=None
            # Missing world alignment is recorded independently for every image.
            # It does not erase that image or imply a new physical camera.
            if generation:registration=generation
            group.append(v)
        if group:output.append((seconds(group[0]['observedAt']),name,'video',group))
    if mic:
        import sound_shifts as shifts
        from dataclasses import replace
        lower=max(start,time.time()-ring.AUDIO_RETENTION)
        for r in shifts.runs(state,lower,end,known,mic) if lower<end else ():
            if r.source!=mic:raise ValueError('microphone binding changed')
            meta=replace(r,sound=None)
            for off in range(r.first,r.last,int(ring.MAX_SECONDS*ring.RATE)):
                finish=min(r.last,off+int(ring.MAX_SECONDS*ring.RATE))
                output.append((r.instant(off)/1e9,mic,'audio',(meta,off,finish)))
    return sorted(output,key=lambda x:x[0],reverse=True)
def indexed_chunks(state,sources,start,end,known=None):
    """Find candidate bins, then check actual bytes only for live holes and selected pages."""
    import local_clip_broker as ring
    from sensor_archive import metadata
    from camera_history_index import stamps
    available=set()
    for src in sources:
        audio=src in source_ids(state)
        media='audio-window' if audio else 'video-frame'
        kind='archive-audio' if audio else 'archive-video'
        def include(t,m):
            if known is not None and t>known:return
            # A sound window is half-open, possibly overlapping two bins.
            if audio:
                a=max(start,seconds(m['startAt']));b=min(t,end)
                if b<=a:return
                first=max(0,int((a-start)//ring.MAX_SECONDS))
                after=math.ceil((b-start)/ring.MAX_SECONDS)
                for k in range(first,after):available.add((k,src,kind))
            elif start<=t<end:
                available.add((int((t-start)//ring.MAX_SECONDS),src,kind))
        index=metadata(state,src,start,end,media) if audio else stamps(state,src,start,end,bin_seconds=ring.MAX_SECONDS)
        for t,m in index:include(t,m)
        if not audio:
            from camera_replay import missing_slots
            for i in missing_slots(state,src,start,end,available):available.add((i,src,kind))
        # A cold-store interruption need not coincide with loss of the sensor.
        # Probe only missing candidate bins within the source's actual rolling
        # lifetime. The existing broker merges partial bins at selection.
        tail=max(start,time.time()-(ring.AUDIO_RETENTION if audio else ring.RETENTION))
        if tail>=end:continue
        for ix in range(int((tail-start)//ring.MAX_SECONDS),math.ceil((end-start)/ring.MAX_SECONDS)):
            if (ix,src,kind)in available:continue
            x=max(tail,start+ix*ring.MAX_SECONDS)
            y=min(end,start+(ix+1)*ring.MAX_SECONDS)
            if y<=x:continue
            for t,m,_ in ring.live_samples(state,src,x,y,media):include(t,m)
    return sorted(((start+ix*ring.MAX_SECONDS,src,kind,(start+ix*ring.MAX_SECONDS,min(end,start+(ix+1)*ring.MAX_SECONDS))) for ix,src,kind in available),key=lambda x:(x[0],x[1]),reverse=True)

def audio_parts(items,a,b,src):
    """Keep the original selection and reconstruct each other disjoint run independently."""
    import local_clip_broker as ring
    if any(m.get('source')!=src for _,m,_ in items):raise ValueError('microphone source mismatch')
    wav,info=ring.make_audio(items,a,b,source=src)
    if not wav:raise ValueError('no retained audio samples')
    parts=[(info,wav)]
    if len(info['runs'])>1:
        by_key={(row[1]['endAt'],row[1]['sha256']):row for row in items}
        for i,run in enumerate(info['runs']):
            if i==info['selectedRun']:continue
            keys=[(w['callbackEndAt'],w['windowSha256'])for w in info['windows']if w['run']==i]
            track=[by_key[x]for x in keys]
            sample,part=ring.make_audio(track,a,b,source=src)
            if not sample or part['runs']!=[run]:raise ValueError('microphone samples changed')
            parts.append((part,sample))
    return parts

def paired_audio(clips):
    """Only the two known tap branches of one capture share a callback grid."""
    import io,wave
    from microphone_registry import DEFAULT
    import local_clip_broker as ring
    # These are the two local branches registered by the capture owner.
    # A separate microphone never inherits their shared sample cadence.
    raw,processed=DEFAULT[:2]
    block=ring._CALLBACK_SAMPLES
    tick=ring._SAMPLE_NS
    step=block*tick
    def samples(wav,start,n):
        with wave.open(io.BytesIO(wav),'rb')as f:
            f.setpos(start)
            pcm=f.readframes(n)
            if len(pcm)!=2*n:raise ValueError('short recording')
            return pcm
    out=[]
    for group in clips.values():
        for aid,ac,aw in group.get(raw,()):
            for bid,bc,bw in group.get(processed,()):
                ra=ac['runs'][ac['selectedRun']];rb=bc['runs'][bc['selectedRun']]
                delta=(sl.us(rb['originAt'])-sl.us(ra['originAt']))*1000
                stride=round(delta/step)
                residual=delta-stride*step
                uncertainty=abs(residual)+1e6*(ra['maxCallbackResidualMs']+rb['maxCallbackResidualMs'])
                if 2*uncertainty>=step:continue
                offset=stride*block+rb['sampleSlice'][0]-ra['sampleSlice'][0]
                a=max(0,offset);b=max(0,-offset)
                count=min(ac['sampleCount']-a,bc['sampleCount']-b)
                if count<=0:continue
                left=samples(aw,a,count);right=samples(bw,b,count)
                out.append(dict(originalArtifactId=aid,processedArtifactId=bid,
                         originalStartSample=a,processedStartSample=b,sampleCount=count,sampleRate=ring.RATE,
                         callbackResidualMs=residual/1e6,pcmIdentical=left==right))
    return out

def select(state,db,entry,allowed,store,*,known=None,clips=None):
    import sound_catalog
    _,src,kind,rec=entry
    if kind=='video':return footage(store,db,src,rec,allowed)
    if kind=='archive-video':
        import local_clip_broker as ring
        a,b=rec
        views=[m for t,m,_ in ring.samples(state,src,a,b,'video-frame')if a<=t<b]
        from camera_replay import witnessed
        restored=witnessed(state,src,a,b,allowed,views)
        if restored:views=sorted([*views,*restored],key=lambda m:seconds(m['observedAt']))
        # Each image retains its own calibration and capture-clock descriptor.
        # A sampled sequence does not assert continuous visibility or a fixed camera pose.
        if not views:raise ValueError('no exact retained images')
        # An enrolled camera may upload several actual observations in one
        # batch. A receiver timestamp tie cannot imply a presentation delay.
        # Preserve each packet and offer strictly ordered runs, as for audio.
        groups=[]
        for v in views:
            before=groups[-1][-1] if groups else None
            clock=v.get('captureClock')or{}
            last=(before.get('captureClock')or{})if before else{}
            if (before is None or seconds(v['observedAt'])<=seconds(before['observedAt'])
                    or clock.get('streamEpoch')!=last.get('streamEpoch')):
                groups.append([])
            groups[-1].append(v)
        runs=[footage(store,db,src,g,allowed)for g in groups]
        row=runs[0]
        if len(runs)>1:
            row['additionalRuns']=runs[1:]
            row['runOrder']=[r['artifactId']for r in runs]
            row['runBasis']='Independent receiver runs split on arrival ties or source stream changes. Original packet times and sequence numbers retained.'
        row['windowSamples']=len(views)
        row['sampledWindow']={'startAt':when(a),'endAt':when(b)}
        row['coverage']=summary_of_instants([seconds(v['observedAt']) for v in views],a,b)
        if restored:
            row['recoveredFrames']=len(restored)
            row['recoveryBasis']='Archived camera stream reproduced the original timestamped JPEG hash. No new exposure, continuous recording or camera calibration is inferred.'
        row['basis']='Sampled images only, with independent frame geometry. No continuous capture or stationary camera implied.'
        return row
    if kind=='archive-audio':
        import local_clip_broker as ring
        a,b=rec
        items=[x for x in ring.samples(state,src,a,b,'audio-window')if known is None or x[0]<=known]
        parts=audio_parts(items,a,b,src)
        rows=[sound_clip(store,db,src,info,allowed)for info,_ in parts]
        row=rows[0];info=parts[0][0]
        row['coverage']={k:info.get(k) for k in ('status','requestedStart','requestedEnd','actualStartAt','actualEndAt','gaps')}
        if len(rows)>1:
            row['additionalRuns']=rows[1:]
            row['coverage']['runOrder']=[x['artifactId']for x in sorted(rows,key=lambda x:seconds(x['interval']['startAt']))]
        if clips is not None:
            clips.setdefault((a,b),{})[src]=[(x['artifactId'],i,w)for x,(i,w) in zip(rows,parts)]
        return row
    r,lo,hi=rec
    dt=hi-lo
    info,pos=sound_catalog.extract(state,r,dict(centerSample=lo-r.first+dt//2),dt/sound_catalog.shifts.RATE)
    if info['sampleCount']!=dt or abs(sl.recorded(info).origin_ns-r.instant(lo))>1000:
        raise ValueError('sample interval mismatch')
    return sound_clip(store,db,src,info,allowed)

def execute(state,db,args,allowed,*,store=None):
    import local_clip_broker as ring
    if store is None:store=state
    if set(args)-{'operation','sources','kind','artifactId','senseRequestId','timeRange','marginSeconds',
                  'offset','limit','knownAt','allPeaks','allPatches','exampleArtifactId','sequenceSha256','region','frameSet','unionCursor','semanticLabels','soundLabels','nativeArtifactIds'}:raise ValueError('unexpected history fields')
    kind=args.get('kind','coverage')
    if kind=='acoustic-localization':
        if any(args.get(k) for k in ('artifactId','senseRequestId','timeRange','exampleArtifactId')):
            raise ValueError('choose existing native audio artifact IDs')
        selected=args.get('sources',allowed);sw._scope(selected,allowed)
        from acoustic_history import analyze_history
        return analyze_history(state,store,args.get('nativeArtifactIds'),selected,known_at=args.get('knownAt'))
    if 'nativeArtifactIds' in args:raise ValueError('native artifact IDs require acoustic-localization')
    if kind=='sound-events':
        if not args.get('artifactId') or args.get('senseRequestId') or args.get('timeRange'):raise ValueError('choose one exact retained audio artifact')
        selected=args.get('sources',allowed);sw._scope(selected,allowed)
        from yamnet_sound import classify
        return classify(store,db,args['artifactId'],selected,known_at=args.get('knownAt'),include_windows=True,labels=args.get('soundLabels'))
    if 'soundLabels' in args:raise ValueError('sound labels require sound-events')
    if kind=='semantic-features':
        if not args.get('artifactId') or args.get('senseRequestId') or args.get('timeRange'):raise ValueError('choose one exact generic object mask artifact')
        selected=args.get('sources',allowed);sw._scope(selected,allowed)
        from segment_inference_libre import semantic_features
        return semantic_features(state,db,store,args,selected)
    if 'semanticLabels' in args:raise ValueError('semantic labels require semantic-features')
    if kind=='object-mask-propagation':
        if not args.get('artifactId') or not args.get('exampleArtifactId') or args.get('senseRequestId') or args.get('timeRange'):raise ValueError('choose one retained video and one exact original mask seed')
        selected=args.get('sources',allowed);sw._scope(selected,allowed)
        from object_mask_history import run
        return run(state,db,store,args,selected)
    if kind=='object-tracks':
        if not args.get('artifactId') or args.get('senseRequestId') or args.get('timeRange'):raise ValueError('choose one exact retained video artifact')
        selected=args.get('sources',allowed);sw._scope(selected,allowed)
        from object_tracks import run
        return run(state,db,store,args,selected)
    if kind=='transcript':
        if not args.get('artifactId') or args.get('senseRequestId') or args.get('timeRange'):raise ValueError('choose one exact retained audio artifact')
        selected=args.get('sources',allowed);sw._scope(selected,allowed)
        if not isinstance(selected,(list,tuple,set)) or not selected:raise ValueError('authorized audio source required')
        from moonshine_retained import transcribe
        return transcribe(store,db,args['artifactId'],selected,known_at=args.get('knownAt'))
    if kind=='time-union' and (args.get('artifactId')or args.get('senseRequestId')):
        from time_union import selection_args
        args=selection_args(store,args,allowed)
    if kind!='time-union' and any(k in args for k in ('unionCursor','frameSet')):raise ValueError('time-union options require a time-union')
    limit=args.get('limit',6);offset=args.get('offset',0)
    if type(limit)is not int or limit<=0 or type(offset)is not int or offset<0:raise ValueError('invalid page')
    if args.get('sources')is not None and (not isinstance(args['sources'],list) or not args['sources']):raise ValueError('source list required')
    if kind in ('sounds-like','looks-like'):
        if not args.get('exampleArtifactId')or args.get('senseRequestId')or args.get('artifactId'):
            raise ValueError('select an exampleArtifactId and optional search interval')
        if not args.get('timeRange'):args={**args,'timeRange':{'durationSeconds':ring.AUDIO_RETENTION}}
    elif kind=='patch-history':
        if args.get('artifactId')or args.get('senseRequestId'):raise ValueError('select an exampleArtifactId or region')
        if not args.get('timeRange'):args={**args,'timeRange':{'durationSeconds':300.}}
    elif args.get('exampleArtifactId'):raise ValueError('example requires a search method')
    a,b,anchors=bounds(state,args,allowed)
    known=min(time.time(),seconds(args['knownAt']) if args.get('knownAt') else time.time())
    if b>known+0.001:raise ValueError('interval extends past knowledge time')
    b=min(b,known)
    if b<=a:raise ValueError('invalid observation window')
    sources=sorted(set(args.get('sources',allowed)))
    sw._scope(sources,allowed)
    mic=source_mic(state)
    audio_sources=[n for n in sources if n in source_ids(state) or n==mic]
    cams=[n for n in sources if n not in audio_sources]
    if mic not in sources:mic=audio_sources[0] if len(audio_sources)==1 else None
    base=dict(status='ok',newObservation=False,sources=sorted(set(sources+anchors)),
        timeBasis='Receiver timestamps and nominal audio sample time. Simultaneous physical capture, activity and occlusion are unknown.')
    if kind=='patch-history':
        from patch_timing import run as patch
        return patch(state,db,store,allowed,cams,a,b,known,args,base,offset,limit)
    if kind=='time-union':
        import time_union
        return time_union.execute(state,db,store,cams,allowed,a,b,known,args)
    if kind=='frame-step':
        from native_steps import search
        return search(state,db,store,cams,allowed,known,args,base,offset,limit)
    if kind=='cross-view':
        from cross_view_history import search
        ctx=dict(base,sources=sorted(set(cams+anchors)))
        return search(state,db,store,cams,allowed,a,b,known,args,ctx,offset,limit)
    if kind=='native-samples':
        from native_audio_reference import query
        chosen=args.get('sources') or audio_sources
        result=query(state,store,chosen,a,b,allowed,offset=offset,limit=limit,known=known)
        result['window']={'startAt':when(a),'endAt':when(b)};result['knownAt']=when(known)
        if result.pop('hasMore'):result['nextPage']={'kind':kind,'sources':chosen,'timeRange':result['window'],'knownAt':result['knownAt'],'offset':offset+len(result['result']),'limit':limit}
        return result
    if kind=='visual-changes':
        from visual_history import execute as visual
        return visual(state,db,store,allowed,cams,a,b,known,args,base,offset,limit)
    if args.get('region') is not None:raise ValueError('region requires visual changes')
    if kind in ('together','sound-changes','sounds-like'):
        from retained_selection import route
        return route(state,db,store,allowed,sources,cams,audio_sources,mic,a,b,known,args,base,offset,limit,kind)
    if kind=='looks-like':
        from visual_example import search
        return search(state,db,store,allowed,cams,a,b,known,args,base,offset,limit)
    if kind=='coverage':
        rows=load_rows(state,db,allowed,set(sources),a,b,known)
        base['support']=source_report(state,rows,cams,mic,a,b,known,audio_sources)
        try:
            from visual_history import recent_counts
            count=recent_counts(state,cams,a,b,known)
            if count:
                base['visualChanges']=count
                base['getVisualChanges']=dict(kind='visual-changes',timeRange=dict(startAt=when(a),endAt=when(b)),sources=sorted(count))
        except (sqlite3.Error,OSError):
            base['changeIndex']='unavailable'
        base['meaning']='Camera exposures and pose rows are instants, not continuous visibility. Raw availability is checked now. Stored image times can include expired pictures. Earlier receipts can be opened with sense_reference.'
        base['getSamples']=dict(kind='samples',timeRange=dict(startAt=when(a),endAt=when(b)),sources=sources)
        result=page(rows,base,kind,a,b,known,offset,limit,args)
        for row in result['result']:
            if row['kind'] in ('image','audio','video'):
                row['mediaAvailableNow']=retained(state,row,allowed)
                if row['mediaAvailableNow']:row['original']=dict(artifactId=row['artifactId'],format='original')
        return result
    if kind=='samples':
        from sensor_archive import policy
        available=indexed_chunks(state,sources,a,b,known) if policy(state) else chunks(state,cams,mic,a,b,known)
        data=[dict(at=when(t),source=s,media=m.removeprefix('archive-'))for t,s,m,z in available]
        values=available
        base['meaning']='Indexed windows are candidates. Each selected sample requires retained originals. No silence or images have been inserted.'
    else:raise ValueError('unsupported history query')
    signature=sw._sha([kind,data])
    if 'sequenceSha256'in args and args['sequenceSha256']!=signature:
        return dict(base,status='unavailable',reason='Retained samples changed. Start a new selection to avoid silently skipping a page.')
    base['sequenceSha256']=signature
    result=page(data,base,kind,a,b,known,offset,limit,args)
    if 'nextPage'in result:result['nextPage']['sequenceSha256']=signature
    output=[];clips={};pairs=[]
    # Indexed clips are grouped chronologically. Release bytes after each
    # time bin, even if the caller selects a long page.
    for value in values[offset:offset+limit]:
        if clips and value[0]!=next(iter(clips))[0]:
            pairs.extend(paired_audio(clips))
            clips.clear()
        try:
            entry=select(state,db,value,allowed,store,known=known,clips=clips)
        except (FileNotFoundError,ValueError)as exc:
            entry=dict(status='unavailable',reason='Selected media changed or could not be verified.',at=data[offset+len(output)]['at'])
        output.append(entry)
    result['result']=output
    if clips:pairs.extend(paired_audio(clips))
    if pairs:
        result['pairedAudio']=pairs
        result['pairBasis']='Two versions of one capture in the same selected window on this page. Zero-based offsets follow the common callback cadence. Equality checks the actual samples. A difference does not establish a second event or identify its origin.'
    if not output and not data:result.update(status='unavailable',reason='No retained result for this interval.')
    return result
