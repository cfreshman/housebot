"""Bounded browsing over the site's existing archive. No capture or retention changes."""
import time
import sensory_workspace as sw
import local_clip_broker as ring
from sensor_archive import retention
def source_for_reference(state,args,audio,allowed,known):
    if args.get('exampleArtifactId'):
        ref=sw.read_item(state,args['exampleArtifactId'],allowed_sources=allowed,known_at=known)
        if ref['kind']not in ('audio','sound-change'):raise ValueError('choose a recorded sound')
        if ref['source']not in audio:raise ValueError('example not on a selected microphone')
        return ref['source']
    if args.get('artifactId')or args.get('senseRequestId'):
        _,items=sw._selected(state,{k:args[k]for k in ('senseRequestId','artifactId') if k in args},allowed)
        refs={x['source']for x in items if x.get('kind')in ('audio','sound-change')}
        if len(refs)==1:
            mic=next(iter(refs))
            if mic in audio:return mic
    return None
def route(state,db,store,allowed,sources,cams,audio,default,a,b,known,args,base,offset,limit,kind):
    import history_sensor as hist
    from acoustic_pages import page
    from joint_history import together
    tied=source_for_reference(state,args,audio,allowed,known)
    selected=([tied] if tied else list(audio) if args.get('sources')else [default]if default else list(audio))
    if not selected:
        if kind!='together':raise ValueError('authorized microphone required')
        selected=[None]
    seconds=60. if kind=='together'else float(ring.AUDIO_RETENTION)
    # Work through time pages instead of filling RAM with weeks of decoded samples.
    # The shared strip keeps a clip crossing a page boundary inspectable in the adjacent result.
    horizon=retention(state,ring.RETENTION if kind=='together'and not audio else ring.AUDIO_RETENTION)
    support_start=max(a,known-horizon)
    window=max(support_start,b-seconds)if support_start<b else a
    next_window=None
    if window>a and support_start<b:
        if window>support_start:
            next_window=dict(kind=kind,timeRange=dict(startAt=hist.when(a),endAt=hist.when(min(b,window+ring.MAX_SECONDS))),
                   sources=sorted(sources),limit=limit,knownAt=hist.when(known))
            if args.get('exampleArtifactId'):next_window['exampleArtifactId']=args['exampleArtifactId']
            if args.get('allPeaks'):next_window['allPeaks']=True
        base=dict(base,requestedWindow=dict(startAt=hist.when(a),endAt=hist.when(b)),
                  outsideRetentionSeconds=round(max(0,support_start-a),6),
                  selectionOrder='Ranked within this time page. Adjacent windows share up to one clip for boundary coverage.')
    if support_start>=b:
        return dict(base,status='unavailable',reason='No original sample in this interval remains under the current retention policy.',result=[],total=0)
    multiple=len(selected)>1
    by_channel=[]
    for name in selected:
        grant=[*cams,*([name]if name else [])]
        sw._scope(grant,allowed)
        inputs=dict(args,sources=grant)
        ctx=dict(base,microphoneSource=name)
        if kind=='together':
            if not cams:raise ValueError('select at least one camera for joint history')
            candidate=together(state,db,store,allowed,grant,cams,name,window,b,known,inputs,ctx,offset,limit)
        else:
            candidate=page(state,db,store,allowed,name,window,b,known,inputs,ctx,offset,limit,kind)
        if next_window:candidate['earlierWindow']=dict(next_window,sources=grant)
        by_channel.append(candidate)
    if multiple:
        result=dict(base,kind=kind,channels=by_channel,window=dict(startAt=hist.when(window),endAt=hist.when(b)),
              meaning='Each measurement refers to one selected microphone stream. Raw and processed versions may overlap and do not establish independent events.')
        if next_window:result['earlierWindow']=next_window
        return result
    return by_channel[0]
