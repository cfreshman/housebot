"""Compact read of active placements through the same resolver as a single pin.

No geometry creation, visibility inference, revision or identity decision.
The two original query cutoffs apply to every row, including continuation pages.
"""
from math import isfinite

def relationships(c,page,rows):
    """Keep catalog associations next to the positions an agent compares."""
    import json
    import knowledge_ledger as ledger
    from claim_corrections import active_clause
    at=ledger.stamp(page['asof'])
    known=ledger.stamp(page['knownAt'])
    live,params=active_clause(c,known)
    ids={r['id'] for r in rows}
    if not ids:return []
    arguments=json.dumps(sorted(ids))
    selected=[]
    seen=set()
    sql="""SELECT a.entity_id,a.id,a.predicate,a.scope,a.status,a.value_json
       FROM assertion a WHERE a.semantics='entity-relation-hypothesis'
       AND a.valid_from<=? AND a.recorded_at<=? AND """+live+"""
       AND (a.entity_id IN (SELECT value FROM json_each(?)) OR
            json_extract(a.value_json,'$.targetEntity') IN (SELECT value FROM json_each(?)))
       ORDER BY a.valid_from DESC,a.recorded_at DESC,a.id"""
    for subject,aid,predicate,scope,status,doc in c.execute(sql,(at,known,*params,arguments,arguments)):
        v=json.loads(doc);target=v.get('targetEntity')
        if v.get('subjectEntity')!=subject or not target:continue
        key=(subject,predicate,target,scope)
        if key in seen:continue
        seen.add(key)
        when=v.get('observedRange') or {}
        selected.append(dict(subject=subject,predicate=predicate,target=target,scope=scope,status=status,
            assertionId=aid,observedFrom=when.get('startAt'),observedThrough=when.get('endAt'),
            **({'otherName':v.get('subjectLabel') if subject not in ids else v.get('targetLabel')}
               if subject not in ids or target not in ids else {})))
    return selected

def overview(c,state,page,resolve,basis):
    if not page.get('pins'):return page
    frame=basis(state)
    selected=[]
    for row in page['pins']:
        item=resolve(c,state,row['id'],page['asof'],page['knownAt'])
        if item.get('mapTransformSha256') not in (None,frame['mapTransformSha256']):
            raise ValueError('map changed during read')
        positions=[]
        for a in item.get('active',[]):
            body=a['value']
            g=body['geometry']
            entry=dict(revisionId=a['id'],mapCompatible=a.get('mapCompatible') is True,
                       status=a.get('status'),kind=g.get('type'),observedAt=body.get('lastRegionObservedAt') or body.get('lastSeenAt'))
            if entry['mapCompatible'] and body.get('mapTransformSha256')==frame['mapTransformSha256']:
                point=g.get('centerXYZ')
                if isinstance(point,list) and len(point)==3 and all(type(z)in(float,int) and isfinite(z) for z in point):
                    entry['centerXYZ']=point
                estimate=g.get('locationUncertainty') or {}
                radius=estimate.get('mapRadius')
                if radius is None:radius=g.get('radius')
                if type(radius)in(float,int) and isfinite(radius) and radius>=0:
                    entry['radius']=radius
                    entry['radiusKind']=a.get('radiusKind','original-region')
                    scale=item.get('metersPerMapUnit')
                    if type(scale)in(float,int) and isfinite(scale) and scale>0:
                        entry['approximateMeters']=round(radius*scale,4)
                if g.get('type')=='projected-search-sphere':entry['meaning']='search area'
                if (g.get('scanContext') or {}).get('firstFace')=='back':entry['meaning']='reverse crossing'
            else:entry['mapCompatible']=False
            positions.append(entry)
        selected.append({**row,'status':item['status'],'active':positions})
    if basis(state)['mapTransformSha256']!=frame['mapTransformSha256']:
        raise ValueError('map changed during read')
    import sqlite3
    links={}
    try:
        related=relationships(c,page,selected)
        if related:
            links={'recordedRelations':related,
                 'relationScope':'Latest assertions per pair, predicate and scope touching this page. These are recorded hypotheses. Separate markers may refer to the same thing. Read by assertionId for the evidence or query relations for history.'}
    except (ValueError,TypeError,ImportError,sqlite3.Error,KeyError):
        links={'relationScope':'unavailable'}
    return {**page,**frame,**links,'pins':selected,'positionSummary':'active revisions',
        'note':'Coordinates and radii use the named map frame. Physical distances are approximate where scale is available. Placements are hypotheses. Presence now is unknown. Ambiguous subjects retain all active alternatives. Use resolve for one subject’s history and evidence.'}
