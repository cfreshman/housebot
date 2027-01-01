"""Read recorded sound evidence by source, acquisition time, or citation.

This view is metadata only. Discovery of a temporal neighbor is separate
from shared sample lineage, physical synchronization and emitter identity.
"""
import json,time
from datetime import datetime,timezone
import knowledge_ledger as k
from claim_artifacts import grants
from claim_corrections import active_clause
from evidence_acoustics import inspect as acoustic_view
from scene_samples import RecordingIndex,recording_reference
from world_entities import CANONICAL

def stamp(s):
    x=datetime.fromisoformat(s.replace('Z','+00:00'))
    if x.tzinfo is None:raise ValueError('absolute timestamp required')
    d=x-datetime(1970,1,1,tzinfo=timezone.utc)
    return (86400*d.days+d.seconds)*1000000+d.microseconds

def selection(c,at,known,allowed,charts=None):
    rows=c.execute("""SELECT id,source_id,source_kind,observed_at,recorded_at,metadata
        FROM evidence WHERE source_kind IN ('sensory-artifact','local-scene-description')
          AND observed_at<=? AND recorded_at<=?
          AND (json_extract(metadata,'$.frame.audioCoverage.sampleCount')>0 OR
               json_extract(metadata,'$.kind') IN ('audio','sound-change','graph'))""",(at,known))
    for row in rows:
        m=json.loads(row['metadata'])
        if row['source_kind']=='local-scene-description':
            f=m.get('frame') or {};a=f.get('audioCoverage')or{}
            src=a.get('source');sources=set(f.get('sources')or[])
            sources.update(v.get('source')for v in (f.get('views')or[]))
            sources.add(src)
            start,end=a.get('actualStartAt'),a.get('actualEndAt')
            if not start or not end or not src or not sources<=allowed:continue
            # The entire multi-input receipt must be visible at this cutoff.
            if any(k.stamp(x['observedAt'])>at for x in (f.get('views')or[]) if x.get('observedAt')):continue
            kind='interpretation'
            info=dict(sampleCount=a['sampleCount'],sampleRate=a.get('sampleRate'),coverage=a.get('status'),
                lineage='verified' if recording_reference(m) else 'unverified',
                read=dict(kind='scenes',evidenceId=row['id']))
            raw=m
        elif m.get('kind')=='graph':
            chart=(charts or {}).get(row['id'])
            if not chart:continue
            src=chart['source'];sources={src};start=chart['startAt'];end=chart['endAt']
            kind='analysis-plot';raw=None
            info=dict(artifactId=m['artifactId'],senseRequestId=m['senseRequestId'],analysisWindow=chart)
        else:
            x=acoustic_view(row,m)
            if not x or x['source']not in allowed:continue
            src=x['source'];sources={src};start=x['startAt'];end=x['endAt'];kind=m['kind']
            info=dict(sampleCount=x['sampleCount'],sampleRate=x['sampleRate'],artifactId=m['artifactId'],
               senseRequestId=m['senseRequestId'])
            if x.get('marker'):info['marker']=x['marker']
            raw=None
        lo,hi=stamp(start),stamp(end)
        if lo>=hi or hi>round(at*1e6):continue
        result=dict(evidenceId=row['id'],type=kind,source=src,sources=sorted(sources),
            startAt=start,endExclusive=end,recordedAt=k.iso(row['recorded_at']),**info)
        yield row['id'],(lo,hi,result,raw)

def resolve_claim(c,identity,at,known):
    active,values=active_clause(c,known)
    return {r[0]for r in c.execute(f"""SELECT l.evidence_id FROM assertion a JOIN entity n ON a.entity_id=n.id
        JOIN assertion_evidence l ON a.id=l.assertion_id WHERE a.id=?
        AND n.kind IN (?,?,?) AND a.valid_from<=? AND a.recorded_at<=? AND {active}""",
        (identity,*CANONICAL,at,known,*values))}

def page(c,args,asof,limit,*,allowed=None):
    allowed=grants() if allowed is None else set(allowed)
    at=stamp(asof)/1e6;known=stamp(args['knownAt'])/1e6 if args.get('knownAt') else time.time()
    offset=args.get('offset',0)
    if type(offset)is not int or offset<0:raise ValueError('invalid offset')
    if args.get('source')and args['source']not in allowed:raise ValueError('source unavailable')
    if args.get('assertionId')and args.get('evidenceId'):raise ValueError('choose an anchor')
    base=dict(status='ok',kind='recordings',asof=asof,knownAt=k.iso(known),offset=offset,result=[],
        hasMore=False,total=0,sources=[],nextPage=None,
        scope='Filed audio windows, measurements, available analysis plots and interpretations. Use sense_history coverage or native-samples for retained sensor data.',
        basis='Indexed recordings and judgments. Time windows use receiver or nominal sample clocks, end exclusive. An overlap alone does not establish shared sound, a speaker, a cause or clock alignment. Reads never play or capture media.')
    from recorded_plots import verified,unique_selection
    chart_ids=[r[0]for r in c.execute("""select id from evidence where source_kind='sensory-artifact'
        and json_extract(metadata,'$.kind')='graph'and observed_at<=? and recorded_at<=?""",(at,known))]
    charts=verified(c,chart_ids,allowed)
    if charts is None:base['plotStatus']='unavailable'
    if charts:
        base['plotBasis']='A plot covers an analysis range. Equal recorded sample selections can produce several plots. Bins show contributions. Inspect gaps and sample identity before comparing. No listening judgment or emitter is inferred.'
    rows=dict(selection(c,at,known,allowed,charts))
    anchored=bool(args.get('assertionId')or args.get('evidenceId'))
    keys=resolve_claim(c,args['assertionId'],at,known)if args.get('assertionId')else ({args['evidenceId']}if args.get('evidenceId')else set())
    anchors=sorted(keys.intersection(rows))
    if anchored and not anchors:
        return dict(base,status='unavailable',reason='No eligible sound recording at these source and time bounds.')
    lower=stamp(args['since']) if args.get('since')else None
    upper=stamp(args['until']) if args.get('until')else None
    if lower is not None and upper is not None and upper<lower:raise ValueError('time order')
    allowed_here={s for ident in anchors for s in rows[ident][2]['sources']}
    spans=[rows[i][:2]for i in anchors]
    from recording_uses import uses
    target=None;names=None
    if args.get('entity'):
        from world_entities import resolve_id
        target=resolve_id(c,args['entity'])
        if target is None:return dict(base,status='unavailable',reason='No matching named subject.')
        names=uses(c,rows,at,known,allowed)
    observed=[]
    for key,(lo,hi,item,record) in rows.items():
        if args.get('source') and item['source']!=args['source']:continue
        start=max(lo,lower)if lower is not None else lo
        stop=min(hi,upper)if upper is not None else hi
        if start>=stop:continue
        if anchored and not any(start<end and stop>begin for begin,end in spans):continue
        if target and not any(x['entityId']==target or x.get('relationTarget')==target for x in names.get(key,[])):continue
        observed.append((key not in keys,-hi,-lo,key))
    observed.sort();base['total']=len(observed)
    if names is None:names=uses(c,{x[-1]for x in observed[offset:offset+limit]},at,known,allowed)
    index_ids=[i for i in anchors if rows[i][3] is not None]
    index=RecordingIndex(rows[i][3]for i in index_ids)
    for *_,identity in observed[offset:offset+limit]:
        lo,hi,item,record=rows[identity]
        allowed_here.update(item['sources'])
        if names.get(identity):
            item['namedUses']=names[identity]
            for use in item['namedUses']:allowed_here.update(use['sources'])
            base['useNote']='Each name is a prior hypothesis that cites this recording. A citation does not identify a sound source. Use kind assertion and its assertionId for the recorded claim.'
        if identity in keys:
            item['match']='cited' if args.get('assertionId')else 'selected'
        elif anchored:
            item['match']='time-overlap'
            if item.get('analysisWindow'):
                selection_id=unique_selection(item['analysisWindow'])
                same=[i for i in anchors if selection_id and unique_selection(rows[i][2].get('analysisWindow')or{})==selection_id]
                if same:item.update(match='same-plot-input',sameSelectionAs=same)
            if record:
                same=[dict(evidenceId=index_ids[pos],sampleRate=m['sampleRate'],sharedSamples=m['sharedSamples'])
                    for pos,m in index.matches(record) if m['sharedSamples']>0]
                if same:
                    item.update(match='shared-samples',sharedWith=same)
        if 'read'in item:item['read'].update(asof=asof,knownAt=base['knownAt'])
        base['result'].append(item)
    base['sources']=sorted(allowed_here)
    if offset+limit<len(observed):
        base['hasMore']=True
        base['nextPage']={**args,'kind':'recordings','limit':limit,'offset':offset+limit,'asof':asof,'knownAt':base['knownAt']}
    return base
