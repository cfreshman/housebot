"""Compare the object of a measurement with the holder of its citation.

A language match selects candidates for inspection. A visually stable bearing
may still point at the wrong object. No identity, depth, or claim is assigned.
"""
import re
from collections import defaultdict
from unicodedata import normalize

# Syntactic boundaries only. No appliance list, room names or known objects.
_TOKEN=re.compile(r"[^\W_]+",re.UNICODE)
_AFTER=re.compile(r"(?:[,;(\[]|\b(?:in front of|hanging from|next to|behind|of the|of a|of an|on top of|to the (?:left|right) of|underneath|under|atop|beneath|above|below|beside|near|on|along|among|against|inside|outside|within|with|adjacent|alongside|including|excluding|where|if|in|at|from|by|and its|without)\b)")
_NOISE=set("a the an is any all only including visible if at left right this that side foreground background center top bottom camera view image frame candidate like possible main object actual clearest appearance one single alone with near of for to or and appears most clearly region unknown distinct separate".split())
def _words(text):
    return [w for w in _TOKEN.findall(normalize('NFKC',text or '').casefold()) if not w.isdecimal()]

def phrase(text,source):
    result=normalize('NFKC',text or '').casefold()
    result=re.sub(r'^(?:if (?:visible|present)|(?:in|on) [^,]+),\s*','',result)
    main=_AFTER.split(result,1)[0]
    skip=_NOISE|set(_words(source))
    return [k for k in _words(main) if k not in skip]

def compare(label,record):
    src=record.get('source')
    topic=phrase(label,src)
    subject=phrase(record['target'],src)
    target=set(subject)
    shared=[t for t in topic if t in target]
    # An ordered two-word name, or a one-word head with no competing
    # qualification, can anchor retrieval. The descriptor is always exposed.
    pairs=set(zip(subject,subject[1:]))
    matched_pair=any(k in pairs for k in zip(topic,topic[1:]))
    if shared and (matched_pair or topic[-1]==subject[-1]):
        return 'target-wording'
    if shared:return 'partial-wording'
    if set(topic).intersection(_words(record['target'])):return 'context-wording'
    return 'no-word-match'

def _intersection(a,b):
    x,y,u,v=a; l,t,r,d=b
    common=max(0,min(u,r)-max(x,l))*max(0,min(v,d)-max(y,t))
    return common/((u-x)*(v-y)+(r-l)*(d-t)-common)

def summarize(label,rows):
    from knowledge_ledger import stamp
    groups=defaultdict(dict)
    for r in rows:
        if compare(label,r)!='target-wording' or not r.get('bearing'):continue
        if r.get('recognition') in ('unseen','uncertain','multiple'):continue
        key=(r['source'],r['bearing'],tuple(r['parentSize']))
        # Different prompts on the same exposure are not separate looks.
        event=r['parentHash']
        existing=groups[key].get(event)
        if not existing or (r.get('modelPredictedIoU')or 0)>(existing.get('modelPredictedIoU')or 0):
            groups[key][event]=r
    summaries=[]
    for (source,bearing,size),items in groups.items():
        values=list(items.values())
        if len(values)<2:continue
        # An actual observed medoid, never an average invented center.
        by_count=[]
        for r in values:
            ratios=[_intersection(r['parentPixelBounds'],p['parentPixelBounds']) for p in values if p is not r]
            by_count.append((sum(ratios)/len(ratios),min(ratios),r))
        mean,low,rep=max(by_count,key=lambda x:(x[0],x[1],x[2]['observedAt']))
        item=dict(source=source,observations=len(values),firstAt=min(r['observedAt']for r in values),
                  lastAt=max(r['observedAt']for r in values),
                  representative={k:rep[k] for k in ('decisionEvidenceId','observedAt','target','parentPixelBounds','parentSize','citation')},
                  meanBoxOverlap=round(mean,4),leastBoxOverlap=round(low,4))
        if rep.get('recognition'):item['representative']['recognition']=rep['recognition']
        other=max((r for r in values if r is not rep),
                  key=lambda r:abs((stamp(r['observedAt'])-stamp(rep['observedAt']))))
        item['compare']={'tool':'spatial_query','args':{
            'operation':'compare_boxes','decisionEvidenceIds':[rep['decisionEvidenceId'],other['decisionEvidenceId']]}}
        summaries.append(item)
    return sorted(summaries,key=lambda s:(-s['meanBoxOverlap'],-s['observations'],s['source']))

def describe(label,record):
    """Mark what phrase was used. An unmatched reference stays available."""
    return dict(wording=compare(label,record),reference=record['decisionEvidenceId'])


def language_summary(label,boxes):
    roles=defaultdict(list)
    for record in boxes:
        roles[compare(label,record)].append(record)
    first=[]
    for key in ('target-wording','context-wording','partial-wording','no-word-match'):
        data=roles.get(key)
        if not data:continue
        representative=data[0]
        first.append(dict(wording=key,count=len(data),example=representative['target'],
                          decisionEvidenceId=representative['decisionEvidenceId']))
    return first


def claim_targets(c,entry,grants):
    """Classify the wording of directly cited boxes, without computing poses."""
    from knowledge_ledger import stamp
    from claim_corrections import active_clause
    entity=(entry.get('entity')or{}).get('entityId') or (entry.get('entity')or{}).get('id')
    at=stamp(entry['asof']);known=stamp(entry['knownAt'])
    name=c.execute("SELECT label FROM entity WHERE id=? AND kind IN ('physical-entity','spatial-pin')",(entity,)).fetchone()
    if not name:return None
    active,params=active_clause(c,known)
    rows=c.execute(f"""
      SELECT d.source_id,d.metadata,d.observed_at FROM assertion a
        CROSS JOIN assertion_evidence l ON l.assertion_id=a.id
        CROSS JOIN evidence d ON d.id=l.evidence_id
      WHERE a.entity_id=? AND a.semantics IN ('model-consolidation-hypothesis','entity-relation-hypothesis')
        AND a.valid_from<=? AND a.recorded_at<=? AND d.observed_at<=? AND d.recorded_at<=?
        AND d.source_kind='decision_evidence' AND json_extract(d.metadata,'$.question.type')='box'
        AND {active} ORDER BY d.observed_at DESC,d.id
    """,(entity,at,known,at,known,*params))
    import json
    items=[];seen=set();sources=set()
    for row in rows:
        if row['source_id'] in seen:continue
        meta=json.loads(row['metadata'])
        from claim_judgments import _inputs
        permitted=_inputs(meta,grants,at)
        if not permitted:continue
        target=(meta.get('question')or{}).get('subject')
        if not target:continue
        seen.add(row['source_id']);sources.update(permitted[1])
        items.append(dict(target=target,decisionEvidenceId=row['source_id'],source=meta.get('source')))
    if not items:return
    return dict(entityId=entity,sources=sorted(sources),directlyCitedBoxes=len(items),
                groups=language_summary(name[0],items),
                inspect={'tool':'sense_reference','args':{'entityId':entity,'asof':entry['asof'],'knownAt':entry['knownAt']}},
                basis='The label can name the target or a nearby thing. These groups compare wording only. Check citedRegions for actual image measurements and companion judgments.')

def for_reference(state,c,entity,items,allowed):
    """Optional location evidence for one requested identity. No acquisition."""
    name=c.execute("SELECT label FROM entity WHERE id=? AND kind IN ('physical-entity','spatial-pin')",(entity,)).fetchone()
    if not name or not items:return
    label=name[0]
    groups=language_summary(label,items)
    for r in items:r['wording']=compare(label,r)
    out={'wording':groups,
        'basis':'These are search leads based on the target phrase. A citation may depict a neighboring thing. Verify the match before using a region for a location.'}
    eligible=[r for r in items if r['wording']=='target-wording' and r['rayStatus']=='retained-ray'
              and r.get('recognition') not in ('uncertain','unseen','multiple')]
    if len(eligible)<2:return out
    from sensory_workspace import config
    from spatial_ray_search import decision_ray,decision_record
    from decision_views import selected_view
    cfg=config()
    paths=[cfg.get('evidenceDb')]+[b.get('evidenceDb') for b in (cfg.get('backends')or{}).values()]
    dbs=[p for p in paths if p]
    estimates=[]
    for original in eligible:
        item=dict(original)
        try:
            # Reference generation, optical witness and lens never transfer
            # to another exposure. The live pin writer must verify them anew.
            ident=item['decisionEvidenceId']
            record=decision_record(ident,dbs)
            view=selected_view(record,item['source'])
            if not view or view['observedAt']!=item['observedAt']:continue
            optical=(view.get('decisionRayWitness')or view.get('staticWorldProjection')or{})
            a=optical.get('alignment',{})
            bearing=(a.get('referenceSha256'),a.get('registrationSha256'),a.get('registrationGeneration'),
                     a.get('lensEpoch'),optical.get('mapTransformSha256'))
            image=view.get('parentSha256') or view.get('sha256')
            if not all(bearing) or not image:continue
            ray=decision_ray(state,ident,item['source'],allowed,dbs)
            if ray.get('mapTransformSha256')!=bearing[-1]:continue
            item.update(parentHash=image,bearing=bearing)
            estimates.append(item)
        except (OSError,KeyError,IndexError,TypeError,ArithmeticError,ValueError,RuntimeError):
            continue
    sets=summarize(label,estimates)
    if sets:
        out['sameView']=sets
        out['meaning']='Repeated estimates from one registered camera view. Similar rectangles across dates show image repeatability alone. They do not establish presence today, physical identity, or independent depth.'
    return out


def shared_reference(views,state):
    """Two saved images can share optics without sharing a clock epoch."""
    from spatial_ray_search import retained_optics
    from camera_coverage import _frame
    from question_evidence import stamp
    import re
    refs=[]
    for v in views:
        if not v or not v.get('source') or not v.get('observedAt') or v.get('annotated'):return None
        item=_frame(v,stamp(v['observedAt']))
        if not item:return None
        packet=v.get('decisionRayWitness') or v.get('staticWorldProjection') or {}
        a=packet.get('alignment') or {}
        ref=a.get('referenceSha256')
        reg=a.get('registrationSha256')
        if not all(isinstance(s,str) and re.fullmatch('[a-f0-9]{64}',s) for s in (ref,reg)):return None
        if not a.get('registrationGeneration') or not a.get('lensEpoch'):return None
        # Age and independent packet restarts do not grant any optical authority.
        # Require both original signed-frame bindings and retained calibration.
        _,th,_,_=retained_optics(state,item['source'],v)
        refs.append(((item['source'],item['size'],th,a['registrationGeneration'],reg,a['lensEpoch'],ref),
                     item['parent'],item['at'],item['optics'][3:]))
    if len(refs)!=2:return None
    x,y=refs
    if x[0]!=y[0] or x[1]==y[1] or x[2]==y[2]:return None
    return dict(registrationSha256=x[0][4],referenceSha256=x[0][6],mapTransformSha256=x[0][2],
                sharedClockEpoch=bool(all(x[3]) and x[3]==y[3]),
                continuityEstablished=False,synchronizationEstablished=False,
                basis='Both exposures were independently checked against the same retained optical reference and parent raster. This supports comparing image areas across restarts. It does not establish continuous coverage or prove that the subject stayed put.')
