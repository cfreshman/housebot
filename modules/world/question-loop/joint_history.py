"""Same receiver window, independent origins. No packet capture and no media persistence."""
from collections import defaultdict
from pathlib import Path
import time
import history_sensor as hist
import local_clip_broker as ring
import media_reference as media
import sample_lineage as sl
import sound_catalog as sound
import sensory_workspace as sw
NOTE='Camera frames and microphone samples selected on their nominal receiver clocks. This does not establish shared exposure time, a continuous visual record, visibility, identity or the cause of a sound.'

def select_frames(state,cams,start,end):
    for src in cams:
        views=[m for at,m,b in ring.samples(state,src,start,end,'video-frame')if start<=at<end]
        for item in views:
            if item['source']!=src:raise ValueError('camera binding changed')
            v={k:value for k,value in item.items() if k!='historicalCalibration'}
            v['parentSha256']=v['sha256']
            yield (sl.us(v['observedAt']),v)

def existing_audio(state,args,allowed):
    if not (args.get('artifactId')or args.get('senseRequestId'))or args.get('marginSeconds'):return None
    sel={k:args[k] for k in ('artifactId','senseRequestId')if k in args}
    req,items=sw._selected(state,sel,allowed)
    rows=[v for v in items if v['kind']=='audio']
    if not rows and len(items)==1 and items[0]['kind']=='sound-change':
        rows=[sw.read_item(state,a,allowed_sources=allowed)for a in items[0]['derivedFrom']]
        rows=[v for v in rows if v['kind']=='audio']
    if not rows:return None
    if len(rows)!=1:raise ValueError('choose a single audio artifact')
    # Link the actual prior selected PCM slice. Do not choose a different set of callbacks.
    item=rows[0]
    with sw.connection(state)as c:
        bound=media._plan(c,state,[item],allowed,None,None)
        bound.materialize()
    return item['payload']['coverage'],item['artifactId']

def groups(state,cams,mic,start,end,known,args,allowed):
    frames=sorted(select_frames(state,cams,start,end),key=lambda pair:(pair[0],pair[1]['source']))
    if not frames:return []
    selections=[]
    # Build one selection per continuous run, split only to fit the existing media reader.
    saved=existing_audio(state,args,allowed) if mic else None
    if saved:
        if saved[0]['source']!=mic:raise ValueError('choose the original microphone for this reference')
        selections=[saved]
    elif mic:
        first=max(start,frames[0][0]/1e6-ring.MAX_SECONDS)
        last=min(end,frames[-1][0]/1e6+ring.MAX_SECONDS)
        if last>first:
            for run in sound.shifts.runs(state,first,last,known,mic):
                if run.source!=mic:raise ValueError('microphone binding changed')
                step=ring.MAX_SECONDS*ring.RATE
                for pos in range(run.first,run.last,int(step)):
                    a=min(run.last-pos,int(step))
                    cover,k=sound.extract(state,run,dict(centerSample=pos-run.first+a//2),a/ring.RATE)
                    selections.append((cover,None))
    else:
        n=0
        while n<len(frames):
            m=n+1
            while m<len(frames) and frames[m][0]-frames[n][0]<ring.MAX_SECONDS*1e6:m+=1
            selected=frames[n:m]
            if len({v['source']for _,v in selected})>=2:
                selections.append((None,selected))
            n=m
    groups=[]
    for coverage,ref in selections:
        if coverage:
            if coverage['source']!=mic:raise ValueError('microphone selection mismatch')
            sig=sl.recorded(coverage)
            if not sig:continue
            chosen=[v for t,v in frames if sig.origin_ns<=t*1000<sig.boundary_ns(sig.count)]
            earlier=coverage['actualStartAt'];later=coverage['actualEndAt']
        else:
            chosen=[v for _,v in ref];ref=None
            earlier=chosen[0]['observedAt'];later=chosen[-1]['observedAt']
        if not chosen:continue
        sources=sorted(set(v['source'] for v in chosen))
        if len(sources)+int(bool(coverage))<2:continue
        groups.append(dict(views=chosen,audio=coverage,prior=ref,
             bounds=dict(startAt=earlier,endAt=later),sources=[*sources,*([mic]if coverage else [])]))
    return groups[::-1]

def archive_selection(state,db,selection,allowed,origin):
    """Create a scoped derived group of immutable sample references. Verify every selected byte now."""
    src=selection['sources'];bounds=selection['bounds'];audio=selection['audio']
    sw._scope(src,allowed)
    rid=sw._sha(['common-sample-window-v1',selection])
    req=sw.envelope('sense_history',rid,src,bounds['endAt'],interval=bounds)
    documents=[];camera={};allframes=defaultdict(list);ids={}
    sig=sl.recorded(audio)if audio else None
    with sw.connection(state,True)as c:
        for slot,view in enumerate(selection['views']):
            item=sw.image_artifact(c,req,view,slot)
            allframes[view['source']].append(item)
        for s,series in allframes.items():
            times=[item['observedAt']for item in series]
            video=sw.add(c,req,'video','video:'+s,dict(samples=times),
                source=s,parents=[item['artifactId']for item in series],frameCount=len(times),observed_at=times[-1],
                interval=dict(startAt=times[0],endAt=times[-1]),basis='Measured samples only. No continuous visibility implied.')
            documents.append(video)
            from video_clocks import delivery
            camera[s]=dict(frameCount=len(times),first=times[0],last=times[-1],artifactId=video['artifactId'],
                deliveryTiming=delivery([x['payload']['view']for x in series]),
                alignmentReported=sum(bool(row['payload']['view'].get('registrationGeneration'))for row in series))
            if sig:
                spacing=sig.boundary_ns(1)-sig.origin_ns
                ix=[(sl.us(t)*1000-sig.origin_ns)//spacing for t in times]
                if not all(0<=x<sig.count for x in ix):raise ValueError('outside measured sound')
                camera[s].update(firstNominalMicIndex=ix[0],lastNominalMicIndex=ix[-1])
        if audio:
            clip=sw.add(c,req,'audio','audio',dict(coverage=audio),source=audio['source'],parents=[selection['prior']]if selection['prior']else [],
                observed_at=bounds['endAt'],interval=bounds,sampleRate=audio['sampleRate'],
                sampleCount=audio['sampleCount'],sampleSha256=audio['sha256'],basis='Microphone samples only. Emitter unknown.')
            documents.append(clip)
            ids.update(audioArtifactId=clip['artifactId'],sampleCount=audio['sampleCount'])
        req['evidenceIds']=[x['evidenceIds'][0]for x in documents]
        req['observations']=[sw.compact(x)for x in documents]
        bound=media._plan(c,origin,documents,allowed,None,None)
        # Raises before commit if the original bytes are gone. No replacement query.
        frame,pictures,wav=bound.materialize()
        if len(pictures)!=len(selection['views']) or (audio and ring.digest(wav)!=audio['sha256']):
            raise ValueError('media changed before reference delivery')
        for summary in frame['videoCoverage']:
            camera[summary['source']]['gapsOver1_5Seconds']=len(summary.get('gaps',[]))
        sw.finish(c,req,NOTE)
    if db:sw._new_evidence(db,state,documents,allowed)
    return dict(senseRequestId=rid,interval=bounds,sources=src,cameras=camera,**ids,
             original=dict(senseRequestId=rid,format='original'),measure=dict(senseRequestId=rid),
             mediaExpiresFrom=hist.when(bound.expiry_us/1e6))
def together(state,db,store,allowed,sources,cams,mic,a,b,known,args,base,offset,limit):
    data=groups(state,cams,mic,a,b,known,args,allowed)
    rows=[dict(interval=r['bounds'],sources=r['sources'])for r in data]
    signature=sw._sha([['common',r['bounds'],[v['sha256']for v in r['views']],(r['audio']or{}).get('sha256')]for r in data])
    if args.get('sequenceSha256') and args['sequenceSha256']!=signature:
        return dict(base,status='unavailable',reason='The shared window changed or expired.')
    base.update(meaning=NOTE,sequenceSha256=signature)
    result=hist.page(rows,base,'together',a,b,known,offset,limit,args)
    if 'nextPage'in result:
        result['nextPage']['sequenceSha256']=signature
        if args.get('artifactId') or args.get('senseRequestId'):
            result['nextPage'].pop('timeRange',None)
            result['nextPage'].update({k:args[k]for k in ('artifactId','senseRequestId','marginSeconds')if k in args})
    if not offset and mic and cams and (args.get('artifactId')or args.get('senseRequestId')):
        try:
            from at_marker import inspect
            around=inspect(state,db,store,cams,mic,args,allowed,known)
            if around:result['atSoundChange']=around
        except (ImportError,FileNotFoundError,ValueError,OSError):
            result['atSoundChange']=dict(status='unavailable',reason='Marker or original samples unavailable.')
    if not data:
        result.update(status='unavailable',reason='No jointly retained samples for the requested sources. Check coverage for earlier measurements.')
    for i,entry in enumerate(data[offset:offset+limit]):
        try:
            result['result'][i]=archive_selection(store,db,entry,allowed,state)
            result['result'][i]['missingSources']=sorted(set(sources)-set(entry['sources']))
        except (ValueError,FileNotFoundError,media.MediaUnavailable):
            result['result'][i].update(status='unavailable',reason='Original samples expired or could not be verified.')
    return result
