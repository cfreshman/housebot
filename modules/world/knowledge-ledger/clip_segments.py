"""Bind recorded description parts to real source samples, including older packet schemas."""
from datetime import datetime


def _stamp(s):
    t=datetime.fromisoformat(s.replace('Z','+00:00'))
    if t.tzinfo is None:raise ValueError('missing timezone')
    return t.timestamp()


def part_scope(record,samples,matched,since=None,until=None):
    parts=record.get('segments')
    if not parts:return {}
    frame=record['frame']
    views=frame.get('views') or []
    coverage=frame.get('audioCoverage') or {}
    count=coverage.get('sampleCount') or 0
    if len(samples)!=len(views)+int(bool(count)):raise ValueError('sample order unavailable')
    for view,sample in zip(views,samples):
        if sample[0]!=view['source'] or not sample[1]==sample[2]==_stamp(view['observedAt']):
            raise ValueError('observation order mismatch')
    if count and (samples[-1][0]!=coverage['source'] or samples[-1][1]!=_stamp(coverage['actualStartAt'])
                  or samples[-1][2]!=_stamp(coverage['actualEndAt'])):raise ValueError('audio interval mismatch')
    packages=record['modelInputPackages']
    assigned=[];used=[];cursor=0;out=[];hits=[]
    for j,part in enumerate(parts):
        indexes=[];mic=None;clip=False
        for k in part['packageIndexes']:
            if type(k) is not int or k<0 or k>=len(packages):raise ValueError('invalid packet index')
            used.append(k)
            p=packages[k]
            if p['mediaType']=='audio/wav':
                a,b=p['startSample'],p['endSampleExclusive']
                if (mic or p['source']!=coverage.get('source') or a!=cursor
                        or not a<b<=count):raise ValueError('invalid audio package')
                first=_stamp(p['observedStartAt']) if a else samples[-1][1]
                last=_stamp(p['observedEndAt']) if b<count else samples[-1][2]
                cursor=b
                mic=[a,b]
                if len(views) in matched and (since is None or last>since) and (until is None or first<=until):
                    clip=True
                continue
            ii=p['viewIndexes']
            if any(type(i) is not int or i<0 or i>=len(views) or views[i]['source']!=p['source'] for i in ii):
                raise ValueError('invalid presented view')
            if [views[i]['sha256'] for i in ii]!=p['frameSha256s']:raise ValueError('frame mismatch')
            indexes.extend(ii)
        assigned.extend(indexes)
        if len(indexes)!=part['frameCount'] or (mic[1]-mic[0] if mic else 0)!=part['audioSampleCount']:
            raise ValueError('presentation counts disagree')
        if clip or any(i in matched for i in indexes):hits.append(j)
        sources=list(dict.fromkeys(views[i]['source'] for i in sorted(indexes)))
        entry={'sampleIndices':sorted(indexes),'cameras':sources}
        if indexes:
            from frame_counts import camera_spans
            entry['cameraSpans']=camera_spans(views,indexes)
            if 'cameraSpans' in part and part['cameraSpans']!=entry['cameraSpans']:
                raise ValueError('mismatched camera count or timestamps')
        if mic:
            entry.update(microphone=coverage['source'],audioStartSample=mic[0],audioEndSampleExclusive=mic[1])
            entry['sampleIndices'].append(len(views))
        if record.get('sourceGrouping')=='by-source' and len(sources)+int(bool(mic))!=1:
            raise ValueError('inconsistent channel scope')
        if part.get('sourceRequest'):
            request=part['sourceRequest']
            supplied=sources+[coverage['source']] if mic else sources
            i=request.get('selectionIndex')
            if (record.get('sourceGrouping')!='by-source' or len(supplied)!=1 or
                    request['source']!=supplied[0] or type(i) is not int or i<0 or
                    frame['sources'][i]!=supplied[0] or
                    request['focus']!=(record.get('focusBySource') or {}).get(supplied[0],record.get('sharedFocus',record.get('focus')))):
                raise ValueError('unmatched task scope')
            entry['selectionIndex']=i
            if request.get('basis')=='focusBySource':entry['appliedFocus']=request['focus']
        out.append(entry)
    if sorted(used)!=list(range(len(packages))) or sorted(assigned)!=list(range(len(views))) or cursor!=count:
        raise ValueError('incomplete recorded scope')
    return {'sourceGrouping':record.get('sourceGrouping','joint'),
            'matchedSegmentIndices':hits,'segmentInputs':out}


def _part_text(record,scope):
    """Return the actual answers for matched model inputs. Never split generated text at a label."""
    parts=record['segments']
    hits=scope['matchedSegmentIndices']
    if not hits:return ''
    rows=[]
    for i in hits:
        description=parts[i].get('description') or ''
        if not isinstance(description,str):raise ValueError('invalid segment output')
        if len(hits)==1:return description
        entry=scope['segmentInputs'][i]
        sources=entry['cameras']+([entry['microphone']] if entry.get('microphone') else [])
        rows.append('['+', '.join(sources)+'] '+(description or '[No description returned]'))
    return '\n\n'.join(rows)


def source_description(record,sources):
    """Select whole independent source answers. Joint answers keep their joint scope."""
    if record.get('sourceGrouping')!='by-source':
        return record.get('description')
    if not record.get('segments') or not sources:
        return None
    try:
        from proposal_context import samples
        spans=samples({},metadata=record)
        matched=[i for i,(source,_,_) in enumerate(spans) if source in sources]
        scope=part_scope(record,spans,matched)
        if not scope.get('matchedSegmentIndices'):return None
        return _part_text(record,scope)
    except (ValueError,KeyError,TypeError,IndexError,OverflowError,AttributeError):
        return None


def observed_scope(record,*args):
    try:
        scope=part_scope(record,*args)
        if not scope:return scope
        hits=scope['matchedSegmentIndices']
        parts=record['segments']
        if len(hits)<len(parts):
            text=_part_text(record,scope)
            scope['matchedSegmentExcerpt']=text if len(text)<=360 else text[:240]+' […] '+text[-100:]
            if hits and all(type(parts[i].get('complete')) is bool for i in hits):
                scope['matchedSegmentsComplete']=all(parts[i]['complete'] for i in hits)
        return scope
    except (ValueError,KeyError,TypeError,IndexError,OverflowError,AttributeError):
        return {'segmentScopeStatus':'unavailable'}


def applied_focus(record,source=None):
    """Describe actual tasks, independent of answer text, slot order and unused defaults."""
    tasks=record.get('focusBySource') or {}
    if not tasks:
        return record.get('focus')
    if record.get('sourceGrouping')!='by-source':
        return None
    shared=record.get('sharedFocus',record.get('focus'))
    names=(record.get('frame') or {}).get('sources') or []
    applied={}
    for segment in record.get('segments') or []:
        request=segment.get('sourceRequest') or {}
        scope=segment.get('inputs') or {}
        inputs=list(scope.get('cameraSources') or [])
        if scope.get('microphoneSource'):inputs.append(scope['microphoneSource'])
        name=request.get('source')
        pos=request.get('selectionIndex')
        if (type(pos) is not int or not 0<=pos<len(names) or names[pos]!=name or inputs!=[name]
            or not isinstance(request.get('focus'),str) or request.get('focus')!=tasks.get(name,shared)):
            return None
        applied[name]=request['focus']
    if source is not None and source in names:return applied.get(source)
    if source is not None and source!=record.get('source'):return None
    if len(applied)==1:return next(iter(applied.values()))
    return '\n'.join('['+name+'] '+applied[name] for name in names if name in applied) or None
