"""Current camera selections. One actual exposure per selected source, no clip interval."""
import hashlib
from question_evidence import canonical, stamp


def plan(args,allowed):
    """Validate the complete request against the broker's trusted list before acquiring anything."""
    if args.get('microphone',False) is not False or args.get('timeRange') is not None:
        raise ValueError('audio requires timeRange')
    world=args.get('worldRegion')
    if 'sources' in args and 'source' in args:raise ValueError('choose source or sources')
    sources=args.get('sources',[args['source']] if 'source' in args else [])
    if (not isinstance(sources,list) or not all(isinstance(s,str) and s in allowed for s in sources)
            or len(set(sources))!=len(sources) or ('sources' in args and not sources)):
        raise ValueError('unknown or duplicate camera')
    if world is not None:
        if sources or args.get('region') is not None or not allowed or not isinstance(world,dict) or set(world)!={'point','radius'}:
            raise ValueError('choose world or source selection')
    elif not sources or (args.get('region') is not None and len(sources)!=1):
        raise ValueError('a local crop requires one camera')
    tasks=args.get('focusBySource')
    if tasks is not None:
        if (not isinstance(tasks,dict) or not tasks or not set(tasks).issubset(allowed if world else sources)
                or any(not isinstance(v,str) or not v.strip() or len(v)>400 for v in tasks.values())):
            raise ValueError('invalid source focus')
    return sources


def ordered(views):
    """Bind the ordered parent views without introducing a synthetic common timestamp."""
    times=sorted([v['observedAt'] for v in views],key=stamp)
    names=[v['source'] for v in views]
    if not times or len(set(names))!=len(names):raise ValueError('invalid still selection')
    identity=hashlib.sha256(canonical([dict(source=v['source'],observedAt=v['observedAt'],
        sha256=v['sha256'],frameVersion=v['frameVersion']) for v in views]).encode()).hexdigest()
    return dict(source='selected-stills',mode='independent current stills',sources=names,views=views,
                observedAt=times[-1],sha256=identity,frameVersion='selected-stills:'+identity,
                observationInterval=dict(firstReceiverObservedAt=times[0],lastReceiverObservedAt=times[-1],
                   receiverSpanMs=round((stamp(times[-1])-stamp(times[0]))*1000,3),
                   synchronization='Independent receiver arrivals. Simultaneous exposure is unknown.'),
                timeBasis='Each image retains its own receiver time. The group time is the latest arrival.')


def assemble(frame,focus,tasks,parts,actor,provided):
    """Preserve actual source and part boundaries for scene history, search and citations."""
    from clip_segments import applied_focus,part_scope
    from frame_counts import camera_spans
    from scene_samples import media_summary
    views=frame['views']
    if len(views)!=len(parts) or not parts:raise ValueError('missing still results')
    segments=[];packages=[];lines=[];archives=[];models=[];elapsed=0
    for i,((request,info),view) in enumerate(zip(parts,views)):
        name,at=view['source'],view['observedAt']
        if request['source']!=name or frame['sources'][i]!=name or request['selectionIndex']!=i:
            raise ValueError('wrong still source')
        if info['submittedSha256']!=view['sha256'] or info['observedAt']!=at or info['source']!=name:
            raise ValueError('different still')
        package=dict(source=name,mediaType='image/jpeg',sha256=view['sha256'],frameSha256s=[view['sha256']],
                     frameCount=1,viewIndexes=[i],observedStartAt=at,observedEndAt=at)
        packages.append(package)
        scope=dict(cameraSources=[name],viewIndexes=[i],microphoneSource=None)
        segment=dict(packageIndexes=[i],sourceRequest=request,inputs=scope,frameCount=1,audioSampleCount=0,
                     observedStartAt=at,observedEndAt=at,cameraSpans=camera_spans(views,[i]),
                     **{k:info[k] for k in ('description','finishReason','clipped','complete','model','elapsedSeconds','usage')})
        archive=info.get('archiveCallId')
        if archive:
            segment['archiveCallId']=archive
            archives.append(archive)
        models.append(info['model'])
        elapsed+=info['elapsedSeconds']
        segments.append(segment)
        suffix='' if info['complete'] else ' (incomplete)'
        lines.append('['+name+' | '+at+']'+suffix+'\n'+info['description'])
    source='world-region' if frame.get('worldRegion') else '+'.join(frame['sources'])
    result=dict(status='model_hypothesis',source=source,frame=frame,model=' + '.join(dict.fromkeys(models)),
                requestMode='current-stills',viewCount=len(views),frameSampleCount=len(views),audioIncluded=False,
                description='\n\n'.join(lines),actorContext=actor,focus=focus,sharedFocusProvided=provided,
                sourceGrouping='by-source',segments=segments,modelInputPackages=packages,
                complete=all(s['complete'] for s in segments),archiveCallIds=archives,elapsedSeconds=elapsed,
                note='One image per answer. Exposure synchronization, identity across views and object depth are unknown.')
    if tasks:
        result.update(focusBySource=tasks,sharedFocus=focus)
        result['focus']=applied_focus(result)
        if not result['focus']:raise ValueError('no task evidence')
        missing=[s for s in tasks if s not in frame['sources']]
        if missing:result['unpresentedFocusSources']=missing
    samples=[(v['source'],stamp(v['observedAt']),stamp(v['observedAt'])) for v in views]
    part_scope(result,samples,set(range(len(views))))
    return {**media_summary(result),**result}
