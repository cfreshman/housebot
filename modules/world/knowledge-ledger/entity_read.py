"""Read-only projections for canonical entities. Use the caller's ledger connection."""
import json
import time

import knowledge_ledger as k
from claim_corrections import active_clause
from knowledge_relations import SEMANTICS, property_key, ts
from world_entities import CANONICAL, KINDS, entity_type, key


# A neighborhood has one edge per directed pair and predicate. Display the
# newest sample across contexts. Scope-specific records remain in relations.
_GRAPH = """
WITH names AS (
    SELECT rowid AS ordinal, id, label, kind FROM entity WHERE kind IN (?,?,?)
), visible AS (
    SELECT a.id, a.entity_id, a.predicate, a.scope, a.semantics, a.status,
           a.valid_from, a.recorded_at,
           CASE WHEN a.semantics=? THEN json_extract(a.value_json,'$.targetEntity') END AS target
    FROM names n JOIN assertion a ON a.entity_id=n.id
    WHERE a.valid_from<=? AND a.recorded_at<=? AND {active}
), revisions AS (
    SELECT a.*, row_number() OVER (
        PARTITION BY a.entity_id, a.target, property_key(a.predicate)
        ORDER BY a.valid_from DESC, a.recorded_at DESC, a.id
    ) AS revision
    FROM visible a JOIN names n ON n.id=a.target
), links AS (
    SELECT id, entity_id AS owner, target AS peer, 'outgoing' AS direction,
           valid_from, recorded_at FROM revisions WHERE revision=1
    UNION ALL
    SELECT id, target, entity_id, 'incoming', valid_from, recorded_at
    FROM revisions WHERE revision=1
)
"""

_INVENTORY = _GRAPH + """
, facts AS (
    SELECT id, owner, peer, direction, valid_from, recorded_at FROM links
    UNION ALL
    SELECT id, entity_id, NULL, NULL, valid_from, recorded_at
    FROM visible WHERE semantics NOT IN (?, 'named-spatial-pin')
), ranked AS (
    SELECT *, row_number() OVER (
        PARTITION BY owner ORDER BY valid_from DESC, recorded_at DESC, id
    ) AS newest,
    sum(direction='incoming') OVER (PARTITION BY owner) AS incoming,
    sum(direction='outgoing') OVER (PARTITION BY owner) AS outgoing
    FROM facts
), activity AS (
    SELECT owner, max(recorded_at) AS changed, max(placement) AS placed
    FROM (
        SELECT entity_id AS owner, recorded_at, semantics='named-spatial-pin' AS placement
        FROM visible WHERE semantics<>?
        UNION ALL
        SELECT entity_id, recorded_at, 0 FROM revisions
        UNION ALL
        SELECT target, recorded_at, 0 FROM revisions
    ) GROUP BY owner
)
SELECT n.*, a.changed, a.placed, r.id AS fact_id, r.direction, r.peer,
       r.incoming, r.outgoing, p.label AS peer_name
FROM names n LEFT JOIN activity a ON a.owner=n.id
LEFT JOIN ranked r ON r.owner=n.id AND r.newest=1
LEFT JOIN names p ON p.id=r.peer
ORDER BY n.ordinal DESC
"""

_NEIGHBORS = _GRAPH + """
, ordered AS (
    SELECT *, count(*) OVER (PARTITION BY direction) AS total,
           row_number() OVER (
               PARTITION BY direction ORDER BY valid_from DESC, recorded_at DESC, id
           ) AS position
    FROM links WHERE owner=?
)
SELECT o.id AS fact_id, o.direction, o.total, o.peer, n.label AS peer_name
FROM ordered o JOIN names n ON n.id=o.peer WHERE o.position<=?
ORDER BY o.valid_from DESC, o.recorded_at DESC, o.id
"""


def _bounds(args, limit, asof):
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError('limit')
    return ts(asof), ts(args['knownAt']) if args.get('knownAt') else time.time()


def _short(value):
    """Summarize only explicit public text values. Don't dump an arbitrary JSON object."""
    if isinstance(value, dict):
        for field in ('observation', 'finding', 'judgment', 'description', 'appearance',
                      'summary', 'state', 'value', 'choice', 'answer', 'text',
                      'assessment', 'interpretation', 'modelJudgment', 'mostLikely',
                      'classification', 'visualJudgment', 'visibleImageDescription',
                      'visibleFeatures', 'comparison', 'candidate', 'identity', 'imageDescription','selected'):
            if isinstance(value.get(field), (str, int, float)):
                value = value[field]
                break
        else:
            # Multiple typed decisions can be consolidated into one property.
            # Use their short categorical answers, never arbitrary nested metadata.
            judgments = value.get('judgments')
            if isinstance(judgments, dict):
                value = ', '.join(v for v in judgments.values()
                                  if isinstance(v, str) and len(v) <= 60)
    if not isinstance(value, (str, int, float)):
        return None
    text = ' '.join(str(value).split())
    if not text or 'base64,' in text.lower() or any(len(t) > 100 for t in text.split()):
        return None
    return text if len(text) <= 160 else text[:157] + '...'


def placement_status(c, ident, asof, known):
    """Resolve the historical pin using the same policy as query_spatial_pins."""
    import spatial_pin
    try:
        resolved = spatial_pin.resolve(c, spatial_pin.STATE, ident, asof, known)
    except (OSError, ValueError, TypeError, KeyError):
        return {'status': 'map-unavailable', 'mapCompatible': None}, {}
    active = resolved.get('active') or []
    info = {'status': resolved['status'], 'mapCompatible': None,
            'recordCount':len(resolved.get('history',[]))}
    if len(active) == 1:
        info['assertionId'] = active[0]['id']
        info['observedAt'] = k.iso(active[0]['valid_from'])
        info['geometryType'] = (active[0]['value'].get('geometry') or {}).get('type')
        info['mapCompatible'] = active[0].get('mapCompatible')
        revision=active[0]['value']
        geometry=revision.get('geometry') or {}
        from position_meaning import position_kind,position_note
        if geometry.get('locationUncertainty'):
            info['locationUncertainty']=geometry['locationUncertainty']
            info['radiusKind']=geometry.get('radiusKind')
        info['positionKind']=position_kind(geometry)
        info['positionBasis']=position_note(info['positionKind'])
        from claim_artifacts import grants
        allowed=grants()
        cameras={v.get('source') for v in (geometry.get('views') or [])}
        if info['mapCompatible'] is True and allowed and cameras<=allowed and geometry.get('centerXYZ') is not None:
            info.update(centerXYZ=geometry['centerXYZ'],radius=geometry.get('radius'),
                       coordinateFrame=revision.get('coordinateFrame'),units=revision.get('units'),
                       mapTransformSha256=revision.get('mapTransformSha256'),
                       currentPresence='unknown',objectIdentityVerified=False)
        else:
            info['coordinatesWithheld']=True
        if active[0].get('placementSupport'):
            info['support'] = active[0]['placementSupport']
        if active[0].get('mapCompatibilityReason'):
            info['reason'] = active[0]['mapCompatibilityReason']
    ids = {r['id'] for r in active}
    return info, {r['id']: (r, r['id'] in ids) for r in resolved.get('history', [])}


def show_pin(claim, versions):
    """Only change the agent-facing view. The original claim stays in the ledger."""
    proof, active = versions.get(claim['id'], ({}, False))
    claim['activePlacement'] = active
    claim['mapCompatible'] = proof.get('mapCompatible')
    if proof.get('placementSupport'):
        claim['placementSupport'] = proof['placementSupport']
    if claim['mapCompatible'] is not True:
        claim['mapCompatibilityReason'] = proof.get('mapCompatibilityReason') or (
            'The current coordinate frame could not be confirmed. Historical evidence is retained.')
        value = claim['value']
        claim['value'] = {k: value[k] for k in (
            'name','units','coordinateFrame','lastSeenAt','lastSeenBasis',
            'mapTransformSha256','decisionEvidenceIds','currentPresence') if k in value}
        claim['value']['coordinatesWithheld'] = True


def project_search(c, results, asof, known=None):
    """Lexical and secondary search can both include a serialized copy of a pin."""
    cache = {}
    for item in results:
        a = item.get('assertion') or {}
        if a.get('semantics') != 'named-spatial-pin':
            continue
        ident = a['entity_id']
        if ident not in cache:
            cache[ident] = placement_status(c, ident, asof, known)[1]
        show_pin(a, cache[ident])
        if a['mapCompatible'] is not True:
            item['content'] = a['label'] + ' — historical placement. ' + a['mapCompatibilityReason']


def citations(c, ids, limit, asof, known, offset=0, exclude=None):
    """An exact shared citation is a lead, never an identity match."""
    if type(offset) is not int or offset < 0:
        raise ValueError('offset')
    if not ids:
        return []
    active, bindings = active_clause(c,known)
    rows = c.execute(f"""
        SELECT ae.evidence_id AS evidenceId, n.id AS entityId, n.label AS name,
               a.id AS assertionId, a.predicate, a.scope, a.semantics
        FROM entity n JOIN assertion a ON a.entity_id=n.id
        JOIN assertion_evidence ae ON ae.assertion_id=a.id
        JOIN evidence e ON e.id=ae.evidence_id
        WHERE n.kind IN (?,?,?) AND (? IS NULL OR n.id<>?)
          AND ae.evidence_id IN (SELECT value FROM json_each(?))
          AND a.valid_from<=? AND a.recorded_at<=?
          AND e.observed_at<=? AND e.recorded_at<=? AND {active}
        ORDER BY a.recorded_at DESC,a.id,ae.evidence_id LIMIT ? OFFSET ?
    """, (*CANONICAL,exclude,exclude,k.enc(sorted(ids)),asof,known,asof,known,*bindings,limit+1,offset))
    return [dict(row) for row in rows]


def uncited_clause(c, at, known):
    active, bindings = active_clause(c,known)
    return (f"""id NOT IN (
        SELECT ae.evidence_id FROM assertion a
        JOIN entity n ON n.id=a.entity_id
        JOIN assertion_evidence ae ON ae.assertion_id=a.id
        WHERE n.kind IN (?,?,?) AND a.valid_from<=? AND a.recorded_at<=? AND {active}
    )""", (*CANONICAL, at, known, *bindings))


def scene_leads(c,at,known,limit):
    """One recent uncited sample per source alongside the recent named work."""
    unused, bindings=uncited_clause(c,at,known)
    rows=c.execute(f"""
        WITH available AS (
            SELECT id,observed_at,json_extract(metadata,'$.source') AS source,
                   json_extract(metadata,'$.focus') AS focus,
                   json_type(metadata,'$.focusBySource') AS has_tasks
            FROM evidence WHERE source_kind='local-scene-description'
              AND observed_at<=? AND recorded_at<=? AND {unused}
        ), grouped AS (
            SELECT *,row_number() OVER (PARTITION BY source ORDER BY observed_at DESC,id) AS rank,
                count(*) OVER (PARTITION BY source) AS total FROM available
        ) SELECT grouped.*,CASE WHEN has_tasks='object' THEN
                 (SELECT e.metadata FROM evidence e WHERE e.id=grouped.id) END AS task_record
          FROM grouped WHERE rank=1 ORDER BY observed_at DESC,id LIMIT ?
    """,(at,known,*bindings,limit))
    from clip_segments import applied_focus
    return [{'source':r['source'],'uncitedCount':r['total'],
             'focus':_short(applied_focus(json.loads(r['task_record'])) if r['task_record'] else r['focus']),
             'observedAt':k.iso(r['observed_at']),'evidenceId':r['id']} for r in rows]


def scene_page(c, args, limit, asof):
    """Existing model descriptions, never frame inputs or full call archives."""
    from proposal_context import samples
    at, known = _bounds(args, limit, asof)
    offset = args.get('offset',0)
    if type(offset) is not int or offset<0:
        raise ValueError('offset')
    from scene_modality import modality
    clause = ["source_kind='local-scene-description'", "observed_at<=?", "recorded_at<=?"]
    params = [at,known]
    lo=ts(args['since']) if args.get('since') else None
    hi=ts(args['until']) if args.get('until') else None
    if lo is not None and hi is not None and hi<lo:
        raise ValueError('since after until')
    source=args.get('source')
    if args.get('evidenceId'):
        clause.append('id=?')
        params.append(args['evidenceId'])
    if args.get('afterEvidenceId'):
        anchor=c.execute("""SELECT observed_at,id FROM evidence WHERE id=?
            AND source_kind='local-scene-description' AND observed_at<=? AND recorded_at<=?""",
            (args['afterEvidenceId'],at,known)).fetchone()
        if anchor is None:
            raise ValueError('scene anchor not in snapshot')
        # Descending receiver time and ascending ID, including equal-time
        # observations. Newer arrivals cannot shift the start of this page.
        clause.append('(observed_at<? OR (observed_at=? AND id>?))')
        params.extend([anchor[0],anchor[0],anchor[1]])
    if args.get('uncitedOnly') is True:
        unused,bindings=uncited_clause(c,at,known)
        clause.append(unused)
        params.extend(bindings)
    # A clip can cover several sources and times. A source match in one view
    # and a time match in another must not satisfy a single observation query.
    # Keep the complete record behind the asof/knownAt boundary. Apply page
    # offsets to the matched stream, never to unfiltered source envelopes.
    records = c.execute('SELECT id,observed_at,recorded_at,metadata FROM evidence WHERE '+
                        ' AND '.join(clause)+' ORDER BY observed_at DESC,id',params)
    rows=[]
    skipped=0
    query=args.get('query')
    if query:
        from scene_excerpt import terms,focus as matched_focus
        wanted=terms(query)
        def matches(text):
            if not isinstance(text,str):return False
            return wanted<=terms(text) if wanted else query.casefold() in text.casefold()
    for r in records:
        m=json.loads(r['metadata'])
        spans=samples(r,metadata=m)
        if any(b>at for _,_,b in spans):
            continue
        envelope=source is None or source==m.get('source')
        # A still exists at one instant. A delivered PCM span ends at the next sample
        # boundary; the uncommitted tail starting there contains no delivered sound.
        matched=[i for i,(sensor,a,b) in enumerate(spans)
                 if (envelope or sensor==source) and (lo is None or b>lo or a==b==lo) and (hi is None or a<=hi)]
        if not matched:
            continue
        if query:
            # Search only descriptions for matching inputs. A word in another
            # camera's separate answer or the caller's focus is not a hit.
            if m.get('segments'):
                from clip_segments import observed_scope
                active=observed_scope(m,spans,matched,lo,hi)
                hits=active.get('matchedSegmentIndices')
                if hits is None:
                    if len(matched)!=len(spans) or not matches(m.get('description')):
                        continue
                elif not any(matches(m['segments'][i].get('description')) for i in hits):
                    continue
            elif not matches(m.get('description')):
                continue
        if skipped<offset:
            skipped+=1
            continue
        rows.append((r,m,spans,matched))
        if len(rows)>limit:
            break
    result = []
    from clip_segments import observed_scope,applied_focus
    for r,m,spans,matched in rows[:limit]:
        preview=min(3,limit)
        related = [] if args.get('uncitedOnly') is True else citations(c,[r['id']],preview,at,known)
        scope=observed_scope(m,spans,matched,lo,hi)
        result.append({
            'evidenceId':r['id'],'source':m.get('source'),'observedAt':k.iso(r['observed_at']),
            'recordedAt':k.iso(r['recorded_at']),'model':m.get('model'),'modality':modality(m),
            'description':m.get('description'),'focus':applied_focus(m),
            **({'matchedFocus':applied_focus(m,source)} if source and m.get('focusBySource') else {}),
            'samples':[{'source':s,'firstAt':k.iso(a),'lastAt':k.iso(b)} for s,a,b in spans],
            'matchedSampleIndices':matched,
            **scope,**(matched_focus(m,scope,query) if query else {}),
            'citedBy':related[:preview],'citationsHaveMore':len(related)>preview,
        })
    next_page=None
    if len(rows)>limit:
        next_page={key:value for key,value in args.items() if key!='offset'}
        next_page.update(kind='scenes',limit=limit,asof=k.iso(at),knownAt=k.iso(known),
                         afterEvidenceId=result[-1]['evidenceId'])
    from scene_samples import attach_audio
    attach_audio(result,(row[1] for row in rows[:limit]))
    from observation_support import support_summary
    import sys
    stage=str(k.P(__file__).resolve().parents[1]/'question-loop-stage')
    if stage not in sys.path:sys.path.append(stage)
    from visual_lineage import visual_lineage
    repeated=visual_lineage((row[1] for row in rows[:limit]),collection='result',
                            matched=[set(r['matchedSampleIndices']) for r in result])
    return {**repeated,'kind':'scenes','status':'ok','result':result,'offset':offset,'nextPage':next_page,
            'fullInputsOnPage':support_summary(row[0] for row in rows[:limit]),
            'asof':k.iso(at),'knownAt':k.iso(known),'hasMore':len(rows)>limit,
            'nextOffset':offset+limit if len(rows)>limit else None,
            'note':'The next page continues with older matching descriptions. Page boundaries need not be contiguous in time. Use nextPage unchanged for this snapshot. '
                   'Descriptions apply to the full input, not necessarily to a matched sample. Indices start at zero. '
                   'Samples can have gaps. Use kind citations and evidenceId for all named claims.'}


def citation_page(c, args, limit, asof):
    at, known = _bounds(args, limit, asof)
    offset = args.get('offset', 0)
    ref = args['evidenceId']
    records = c.execute("""
        SELECT id,source_id,source_kind,observed_at FROM evidence WHERE observed_at<=? AND recorded_at<=?
          AND (id=? OR (source_kind='decision_evidence' AND source_id=?))
    """,(at,known,ref,ref)).fetchall()
    matches = [r['id'] for r in records]
    rows = citations(c,matches,limit,at,known,offset)
    cited = bool(rows) or (offset>0 and bool(citations(c,matches,1,at,known)))
    # An indexed model answer is evidence in its own right, not a claim about
    # a named entity. Keep the native and ledger namespaces explicit.
    evidence=[]
    for r in records:
        item={'evidenceId':r['id'],'kind':r['source_kind'],'observedAt':k.iso(r['observed_at'])}
        if r['source_kind']=='decision_evidence':
            item['decisionEvidenceId']=r['source_id']
            raw=c.execute("""SELECT n.label,a.predicate,a.value_json FROM assertion_evidence ae
                JOIN assertion a ON a.id=ae.assertion_id JOIN entity n ON n.id=a.entity_id
                WHERE ae.evidence_id=? AND n.kind='source-local-query-topic'
                  AND a.semantics='frame-hypothesis' AND a.valid_from<=? AND a.recorded_at<=?
                ORDER BY a.recorded_at DESC,a.id LIMIT 1""",(r['id'],at,known)).fetchone()
            if raw:
                item['modelJudgment']={'subject':raw[0],'attribute':raw[1],'answer':json.loads(raw[2])}
        evidence.append(item)
    active,bindings=active_clause(c,known)
    annotations=[{'assertionId':row['id'],'sourceRecordId':row['entity_id'],
                  'evidenceId':row['evidence_id'],'predicate':row['predicate'],
                  'recordedAt':k.iso(row['recorded_at']),'summary':_short(json.loads(row['value_json']))}
                 for row in c.execute(f"""SELECT a.id,a.entity_id,a.predicate,a.value_json,
                     a.recorded_at,ae.evidence_id FROM assertion a JOIN entity n ON n.id=a.entity_id
                     JOIN assertion_evidence ae ON ae.assertion_id=a.id
                     WHERE n.kind NOT IN (?,?,?) AND a.semantics='model-consolidation-hypothesis'
                       AND ae.evidence_id IN (SELECT value FROM json_each(?))
                       AND a.valid_from<=? AND a.recorded_at<=? AND {active}
                     ORDER BY a.recorded_at DESC,a.id""",(*CANONICAL,k.enc(matches),at,known,*bindings))]
    state='cited' if cited else 'indexed-uncited' if records else 'not-indexed-at-cutoff'
    return {'kind':'citations','status':'ok','result':rows[:limit],'offset':offset,
            **({'sourceAnnotations':annotations,'annotationNote':'Historical annotations on source records, separate from claims about named entities.'} if annotations else {}),
            'citationState':state,'evidence':evidence,'hasNamedClaims':cited,
            'evidenceIds':matches,'asof':k.iso(at),'knownAt':k.iso(known),
            'hasMore':len(rows)>limit,'nextOffset':offset+limit if len(rows)>limit else None,
            'note':('No matching receipt in this ledger at the requested times. Indexing may lag.' if not records else
                    'Receipt indexed. No named claim cites it at the requested times.' if not cited else
                    'Named claims citing this evidence. Shared samples do not establish identity or independent support.')}


def evidence_windows(c, claims, *, asof=None, known_at=None):
    """Return only numeric/time support for a property, never raw model inputs."""
    from proposal_context import samples
    from evidence_acoustics import inspect as acoustic_view
    from recorded_plots import verified,summary,rendered_only,cited_views
    keys={e['id']for a in claims for e in a.get('evidence',[])if e.get('source_kind')=='sensory-artifact'}
    presentations={}
    charts=verified(c,keys,presentations=presentations)
    for claim in claims:
        if claim['semantics'] not in ('model-consolidation-hypothesis', SEMANTICS):
            continue
        if asof and known_at:
            from forecast_feedback import expose
            expose(c,claim,k.stamp(asof),k.stamp(known_at))
        acoustic_citations={};analysis=[]
        shown={ev['id']:presentations[ev['id']]for ev in claim['evidence']if charts and ev['id']in presentations}
        for ev in claim['evidence']:
            row = c.execute('SELECT id,source_kind,source_id,observed_at,metadata FROM evidence WHERE id=?', (ev['id'],)).fetchone()
            if row is None:
                continue
            meta=json.loads(row['metadata'] or '{}')
            if row['source_kind']=='sensory-artifact' and meta.get('kind')=='graph':
                graph=(charts or {}).get(row['id'])
                if graph:
                    ev['analysisWindow']=graph
                    ev['sampleSources']=[graph['source']]
                    analysis.append(graph)
                else:ev['derivedInput']='plot'
                continue
            if rendered_only(meta):
                ev['derivedInput']='judgment of plotted measurements'
                match=cited_views(meta,shown)
                if match:ev['graphInputs']=match
                continue
            audio=acoustic_view(row,meta)
            if row['source_kind']=='local-scene-description' and (meta.get('frame')or{}).get('audioCoverage'):
                acoustic_citations[row['id']]=meta
            if audio:
                ev['acousticWindow']=audio
                observed=[(audio['source'],k.stamp(audio['startAt']),k.stamp(audio['endAt']))]
            else:
                observed = samples(row,metadata=meta)
            lo = min(first for _,first,_ in observed)
            hi = max(last for _,_,last in observed)
            # Coverage bounds are not a claim about event duration or the gaps.
            ev['sampleBounds'] = {'firstAt': k.iso(lo), 'lastAt': k.iso(hi)}
            ev['sampleSources'] = sorted({source for source,_,_ in observed if isinstance(source,str)})
            if len(observed)>1:
                ev['samples'] = [{'source':source,'firstAt':k.iso(first),'lastAt':k.iso(last)}
                                 for source,first,last in observed]
        if analysis:claim['audioAnalysis']=summary(analysis)
        if (asof and known_at and claim.get('id') and not claim.get('correction')
                and (analysis or acoustic_citations or any(v.get('acousticWindow')for v in claim['evidence']))):
            claim['reviewRecordings']={'kind':'recordings','assertionId':claim['id'],'asof':asof,'knownAt':known_at}
        if len(acoustic_citations)>1:
            from cited_sound import shared_sound
            dependency=shared_sound(acoustic_citations,details=True)
            if dependency:claim['sharedSound']=dependency


def recent_support(c, subject, predicate, at, known, limit=3):
    """A few distinct cited samples for the same property, not another model call."""
    active, bindings=active_clause(c,known)
    rows=c.execute(f"""
        WITH links AS (
          SELECT ae.evidence_id,
                 row_number() OVER(PARTITION BY ae.evidence_id ORDER BY a.recorded_at DESC,a.id) AS rk
          FROM assertion a JOIN assertion_evidence ae ON ae.assertion_id=a.id
          WHERE a.entity_id=? AND a.semantics='model-consolidation-hypothesis'
            AND property_key(a.predicate)=? AND a.valid_from<=? AND a.recorded_at<=? AND {active}
        ) SELECT e.id,e.observed_at,e.source_kind,e.metadata,
                 (SELECT x.value_json FROM assertion_evidence raw JOIN assertion x ON x.id=raw.assertion_id
                  WHERE raw.evidence_id=e.id AND x.semantics='frame-hypothesis'
                    AND x.valid_from<=? AND x.recorded_at<=?
                  ORDER BY x.recorded_at DESC,x.id LIMIT 1) AS answer
        FROM links l JOIN evidence e ON l.evidence_id=e.id
        WHERE l.rk=1 AND e.observed_at<=? AND e.recorded_at<=?
        ORDER BY e.observed_at DESC,e.id LIMIT ?
    """,(subject,property_key(predicate),at,known,*bindings,at,known,at,known,limit))
    samples=[]
    for r in rows:
        m=json.loads(r['metadata'])
        source,observed=k.observation_target(m)
        observed=observed or k.iso(r['observed_at'])
        sample={'at':observed,'source':source,'evidenceId':r['id']}
        if r['source_kind']=='decision_evidence' and r['answer']:
            answer=json.loads(r['answer'])
            question=m.get('question') or {}
            criteria=question.get('criteria') or {}
            if answer.get('type')=='choice':
                value=answer.get('value')
                sample['choice']=_short(value)
                if isinstance(criteria,dict) and isinstance(value,str):
                    sample['criterion']=_short(criteria.get(value))
                if isinstance(value,str):
                    sample['modelProbability']=(answer.get('probabilities') or {}).get(value)
            elif answer.get('type')=='noul':
                true=criteria.get('true') if isinstance(criteria,dict) else None
                sample['question']=_short(true or question.get('instructions'))
                sample['modelProbabilityTrue']=answer.get('probability')
            else:
                sample['judgmentType']=answer.get('type')
        elif r['source_kind']=='local-scene-description':
            sample['descriptionExcerpt']=_short(m.get('description'))
        samples.append(sample)
    return samples


def continuity_notes(claims):
    """Display actual writer interpretations separately from measured support."""
    result=[]
    for a in claims:
        value=a['value']
        forecast=(a.get('observation') or {}).get('forecast') or {}
        note=forecast.get('expectation')
        if not note and isinstance(value,dict):
            note=next((value[key] for key in ('continuity','persistence','inferredContinuity')
                       if isinstance(value.get(key),str) and value[key].strip()),None)
        if not note:
            continue
        writers=[entry['actorContext']['agent'] for entry in a.get('submissions',[])
                 if (entry.get('actorContext') or {}).get('agent')]
        result.append({'assertionId':a['id'],'writers':writers,'recordedAt':k.iso(a['recorded_at']),
                       'interpretation':note})
    return result


def property_history(history, page, c=None, at=None, known=None):
    """A reading aid, not a new truth slot. Retain contradictory scopes and samples."""
    from observation_support import claim_support
    groups = {property_key(a['predicate']): [] for a in page
              if a['semantics'] == 'model-consolidation-hypothesis' and 'correction' not in a}
    for a in history:
        if a['semantics'] == 'model-consolidation-hypothesis' and 'correction' not in a:
            group = groups.get(property_key(a['predicate']))
            if group is not None:
                group.append(a)
    out = []
    for name, claims in groups.items():
        newest = claims[0]
        # Count links to the same receipt only once across revisions. Distinct
        # receipts can still point at one frame. Never call them independent.
        times = {e['id']: e['observed_at'] for a in claims for e in a['evidence']}
        support = {frozenset(e['id'] for e in a['evidence']) for a in claims if a['evidence']}
        recent=recent_support(c,newest['entity_id'],newest['predicate'],at,known) if c is not None and len(times)>1 else []
        coverage=claim_support(c,claims) if c is not None else None
        notes=continuity_notes(claims)
        out.append({
            **({'recentEvidence':recent} if recent else {}),
            **({'support':coverage} if coverage else {}),
            **({'latestContinuityNote':notes[0],'continuityNoteCount':len(notes)} if notes else {}),
            'predicate': newest['predicate'], 'propertyKey': name, 'latestScope': newest['scope'],
            'claimCount': len(claims), 'scopeCount': len({v['scope'] for v in claims}),
            'evidenceSetCount': len(support), 'receiptCount': len(times),
            'distinctSampleTimes': coverage['distinctTimeBounds'] if coverage else len(set(times.values())),
            'firstSampleAt': coverage['firstSampleAt'] if coverage else k.iso(min(times.values())) if times else None,
            'latestSampleAt': coverage['lastSampleAt'] if coverage else k.iso(max(times.values())) if times else None,
            'latestAssertionId': newest['id'], 'latestSummary': _short(newest['value']),
            'currentWorldPresence': 'unknown',
        })
    return out


def _fact(c, item, at, known, *, compact=False):
    """Read payload and provenance only for visible rows on this page."""
    row = c.execute(
        'SELECT id,entity_id,predicate,scope,semantics,status,value_json,recorded_at,valid_from FROM assertion WHERE id=?',
        (item['fact_id'],)
    ).fetchone()
    evidence = c.execute("""
        SELECT e.id,e.source_kind,e.observed_at,
               CASE WHEN e.source_kind='decision_evidence' THEN e.metadata END AS decisionMetadata,
               coalesce(json_extract(e.metadata,'$.targetSource'),json_extract(e.metadata,'$.source'),
                        json_extract(e.metadata,'$.frame.source')) AS sensor
        FROM assertion_evidence ae
        JOIN evidence e ON e.id=ae.evidence_id
        WHERE ae.assertion_id=? AND e.observed_at<=? AND e.recorded_at<=?
        ORDER BY e.observed_at DESC,e.id
    """, (row['id'], at, known)).fetchall()
    evidence=sorted((k.observation_index(e) for e in evidence),
                    key=lambda e:(-e['observed_at'],e['id']))
    fact = {
        'assertionId': row['id'], 'predicate': row['predicate'], 'scope': row['scope'],
        'status': row['status'], 'semantics': row['semantics'],
        'recordedAt': k.iso(row['recorded_at']),
        'evidenceObservedAt': k.iso(evidence[0]['observed_at']) if evidence else None,
        'evidenceCount': len(evidence),
        'evidenceIds': [e['id'] for e in (evidence[:1] if compact else evidence)],
        'sourceKinds': sorted({e['source_kind'] for e in evidence}),
        'sources': sorted({e['sensor'] for e in evidence if isinstance(e['sensor'],str)}),
    }
    value = json.loads(row['value_json'])
    from proposal_context import time_view,read_submissions
    meta={'id':row['id'],'semantics':row['semantics']}
    if not item['direction']:
        read_submissions(c,[meta],known)
    timing=value if item['direction'] else meta.get('observation',{})
    fact['time']=time_view(timing,row['valid_from'],at)
    if item['direction']:
        span = value.get('observedRange') or {}
        active, bindings=active_clause(c,known)
        counts=c.execute(f"""
            SELECT count(DISTINCT a.id),count(DISTINCT a.scope),count(DISTINCT e.id),
                   count(DISTINCT e.observed_at)
            FROM assertion a JOIN assertion_evidence ae ON a.id=ae.assertion_id
            JOIN evidence e ON e.id=ae.evidence_id
            WHERE a.entity_id=? AND a.semantics=? AND property_key(a.predicate)=?
              AND json_extract(a.value_json,'$.targetEntity')=?
              AND a.valid_from<=? AND a.recorded_at<=? AND e.observed_at<=? AND e.recorded_at<=?
              AND {active}
        """,(row['entity_id'],SEMANTICS,property_key(row['predicate']),value['targetEntity'],
             at,known,at,known,*bindings)).fetchone()
        fact['relationCoverage']={'claims':counts[0],'scopes':counts[1],
                                  'receipts':counts[2],'sampleTimes':counts[3]}
        subject, target = ('this entity', item['peer_name'])
        if item['direction'] == 'incoming':
            subject, target = target, subject
        fact.update(
            direction=item['direction'], neighborId=item['peer'], neighborName=item['peer_name'],
            summary=_short(f"{subject} {row['predicate']} {target}"),
            observedRange={s: span.get(s) for s in ('startAt', 'endAt')},
            observedEndAt=fact['time']['observedEndAt'],
            expectedExpiryAt=(value.get('forecast') or {}).get('expectedExpiryAt'),
        )
    else:
        fact['summary'] = _short(value)
        if compact:
            active, bindings=active_clause(c,known)
            counts=c.execute(f"""
                SELECT count(DISTINCT a.id), count(DISTINCT e.id), count(DISTINCT e.observed_at)
                FROM assertion a JOIN assertion_evidence ae ON ae.assertion_id=a.id
                JOIN evidence e ON e.id=ae.evidence_id
                WHERE a.entity_id=? AND a.semantics=? AND property_key(a.predicate)=?
                  AND a.valid_from<=? AND a.recorded_at<=? AND e.observed_at<=?
                  AND e.recorded_at<=? AND {active}
            """,(row['entity_id'],row['semantics'],property_key(row['predicate']),
                 at,known,at,known,*bindings)).fetchone()
            fact['propertyCoverage']={'claims':counts[0],'receipts':counts[1],'sampleTimes':counts[2]}
    return fact


def shared_observations(c, page, at, known):
    """Show when two or more of the latest claims used the very same receipt."""
    claims = {entry['latestFact']['assertionId'] for entry in page if entry['latestFact']}
    if len(claims)<2:
        return []
    rows = c.execute("""
        SELECT ae.evidence_id, e.observed_at, group_concat(DISTINCT a.entity_id) AS owners
        FROM assertion_evidence ae JOIN assertion a ON a.id=ae.assertion_id
        JOIN evidence e ON e.id=ae.evidence_id
        WHERE ae.assertion_id IN (SELECT value FROM json_each(?))
          AND e.observed_at<=? AND e.recorded_at<=?
        GROUP BY ae.evidence_id HAVING count(DISTINCT a.entity_id)>1
        ORDER BY e.observed_at DESC,ae.evidence_id
    """,(k.enc(sorted(claims)),at,known))
    return [{'evidenceId':r['evidence_id'],'observedAt':k.iso(r['observed_at']),
             'subjectIds':sorted(r['owners'].split(','))} for r in rows]


def shared_work(c,rows,at,known,limit):
    """A view of the same inventory from the perspective of coverage.
    Count authors of signed claims, not producers of their cited evidence.
    """
    outlines={}
    linked=set()
    for r in rows:
        if r['fact_id'] is None:
            continue
        if r['incoming'] or r['outgoing']:
            linked.add(r['id'])
        elif not r['placed'] and entity_type(r)=='physical':
            outlines[r['id']]=r
    # Keep the whole set reachable through the same inventory. A lack of
    # explicit edges does not imply that no prose mentions a relationship.
    isolated=sorted(outlines.values(),key=lambda r:(r['changed'],r['ordinal']))
    overview={'withExplicitLinks':len(linked),'physicalWithoutLinksOrPins':len(isolated),
              'oldestUnconnectedNames':[r['label'] for r in isolated[:limit]]}
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='proposal_submission'").fetchone():
        return overview
    active,params=active_clause(c,known)
    topics=c.execute(f"""
        WITH work AS (
            SELECT n.label,a.entity_id,property_key(a.predicate) AS property,
                   count(DISTINCT json_extract(p.actor_json,'$.agent')) AS writers,
                   count(DISTINCT a.id) AS claims,count(DISTINCT a.valid_from) AS sample_ends,
                   min(a.valid_from) AS first_sample,max(a.valid_from) AS last_sample,
                   max(p.recorded_at) AS last_write
            FROM assertion a JOIN entity n ON n.id=a.entity_id
            JOIN proposal_submission p ON p.assertion_id=a.id
            WHERE a.semantics='model-consolidation-hypothesis'
              AND n.kind IN (?,?,?) AND a.valid_from<=? AND a.recorded_at<=? AND p.recorded_at<=?
              AND json_extract(p.actor_json,'$.kind')='scheduled' AND {active}
            GROUP BY a.entity_id,property_key(a.predicate)
        ) SELECT * FROM work WHERE writers>1
        ORDER BY writers DESC,sample_ends DESC,last_write DESC,entity_id,property LIMIT ?
    """,(*CANONICAL,at,known,known,*params,limit)).fetchall()
    overview['sharedProperties']=[{'name':r['label'],'property':r['property'],
        'writers':r['writers'],'claims':r['claims'],'distinctEndTimes':r['sample_ends'],
        'latestSampleAt':k.iso(r['last_sample'])} for r in topics]
    overview['basis']='Signed history across scopes. Repeated observation does not imply agreement. The unconnected names have claims but no typed links or pins.'
    return overview


def entity_overview(c, args, limit, asof):
    """Full response for kind=entities, including incoming-only and new identities."""
    at, known = _bounds(args, limit, asof)
    offset, kind = args.get('offset', 0), args.get('entityType')
    if type(offset) is not int or offset < 0:
        raise ValueError('offset')
    if kind is not None and kind not in KINDS:
        raise ValueError('entityType')
    # A lookup is free text, not a new entity label. Its documented limit is
    # 400 characters, whereas world_entities.key validates 120-char names.
    query=args.get('query','')
    if not isinstance(query,str) or len(query)>400:
        raise ValueError('query')
    tokens = query.casefold().split()
    selected=None
    if args.get('entity'):
        from world_entities import lookup
        selected={row['id'] for row in lookup(c,args['entity'])}
    historical = bool(args.get('asof') or args.get('knownAt'))
    from world_entities import registered_names
    registry=registered_names(c,at,known)
    rows,placements=[],{}
    c.create_function('property_key',1,property_key,deterministic=True)
    requested=args.get('placement')
    coverage=dict(missing=0,compatible=0,incompatible=0,unresolved=0)
    if requested is not None and requested not in coverage:
        raise ValueError('placement')
    active, bindings = active_clause(c,known)
    for r in c.execute(_INVENTORY.format(active=active), (*CANONICAL, SEMANTICS, at, known, *bindings, SEMANTICS, SEMANTICS)):
        if selected is not None and r['id'] not in selected:continue
        if historical and r['changed'] is None and r['id'] not in registry:
            continue
        if kind and entity_type(r) != kind:
            continue
        if tokens and not all(t in key(r['label']) for t in tokens):
            continue
        category=None
        if entity_type(r)=='physical' or r['placed'] or requested is not None:
            if r['placed']:
                info=placement_status(c,r['id'],k.iso(at),k.iso(known))[0]
                category={True:'compatible',False:'incompatible'}.get(info['mapCompatible'],'unresolved')
            else:
                info={'status':'not-pinned','recordCount':0,'mapCompatible':None}
                category='missing'
            if entity_type(r)=='physical':
                coverage[category]+=1
            placements[r['id']]={**info,'category':category}
        if requested is not None and category!=requested:
            continue
        rows.append(r)
    # The registry dates when this name was known, never its physical presence.
    # Keep name-only rows after the dated observations in both live and frozen pages.
    rows.sort(key=lambda r: (r['changed'] is not None,r['changed'] or 0,r['ordinal']), reverse=True)
    result = []
    for r in rows[offset:offset + limit]:
        result.append({
            'entityId': r['id'], 'name': r['label'], 'entityType': entity_type(r),
            'hasSpatialPlacement': bool(r['placed']),
            **({'registration':registry[r['id']]} if r['changed'] is None and r['id'] in registry else {}),
            **({'placement':placements[r['id']]} if r['id'] in placements else {}),
            'latestRecordedAt': k.iso(r['changed']) if r['changed'] is not None else None,
            'linkCounts': {d: r[d] or 0 for d in ('incoming', 'outgoing')},
            'latestFact': _fact(c, r, at, known, compact=True) if r['fact_id'] and args.get('kind')!='index' else None,
        })
    end = offset + len(result)
    # A cheap name directory keeps related older labels visible, even when
    # all of the full first page consists of very recent observations.
    unfiltered=not offset and not tokens and not kind and not requested and args.get('kind')!='index'
    leads=scene_leads(c,at,known,limit) if unfiltered else []
    coverage_view=shared_work(c,rows,at,known,min(limit,5)) if unfiltered else None
    return {
        'status': 'ok', 'kind': 'entities', 'result': result, 'total': len(rows),
        'physicalLabelCoverage':coverage,
        **({'sharedWork':coverage_view} if coverage_view else {}),
        'placementNote':'Placement is optional on any named entity. Use entityType to restrict the filter. Physical counts are labels, and compatibility refers to map coordinates only.',
        **({'uncitedScenes':leads,'sceneNote':'Full descriptions are available with kind scenes and evidenceId. Use uncitedOnly for all uncited descriptions. An unused observation may be redundant.'} if leads else {}),
        'offset': offset, 'nextOffset': end if end < len(rows) else None,
        'nextPage':{**args,'offset':end,'limit':limit,'knownAt':k.iso(known),'asof':k.iso(at)} if end<len(rows) else None,
        'hasMore': end < len(rows), 'asof': k.iso(at), 'knownAt': k.iso(known),
        'otherNames': [r['label'] for r in rows[end:end+limit]],
        'sharedObservations': shared_observations(c,result,at,known),
        'note': 'Recent writes first. Other names preview the next page. Continue with nextOffset as offset. '
                'Latest fact uses evidence time and shows one evidence ID. Shared observations show exact citation overlap on this page. Overlap alone cannot establish identity. '
                'Time refers to samples. A missing forecast gives no lifetime. An elapsed estimate is not an observed end. '
                'Placement means a stored pin. Hypotheses do not establish current presence. '
                + ('Registration only dates the name in the catalog. A name alone supplies no observations.' if historical
                   else 'Handles without timed records come last in insertion order.'),
    }


def entity_links(c, ident, args, limit, asof):
    """Merge these fields into kind=entity. Keep the original result array intact."""
    at, known = _bounds(args, limit, asof)
    counts = {'incoming': 0, 'outgoing': 0}
    links = []
    c.create_function('property_key',1,property_key,deterministic=True)
    active, bindings = active_clause(c,known)
    for r in c.execute(_NEIGHBORS.format(active=active), (*CANONICAL, SEMANTICS, at, known, *bindings, ident, limit)):
        counts[r['direction']] = r['total']
        links.append(_fact(c, r, at, known))
    return {
        'links': links, 'linkCounts': counts, 'linksHasMore': len(links) < sum(counts.values()),
        'linksNote': 'One link per directed pair and property. The displayed sample is the newest across scopes. '
                     'Incoming predicates read from the neighbor to this entity. '
                     'Evidence endpoints do not imply continuous observation. Expiry is a forecast. '
                     'Use kind=relations with this entity ID and offset for all revisions.',
    }
