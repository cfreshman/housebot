"""Chronological keyword search across one knowledge snapshot.

The ranked view and the chronological view are separate. The latter filters
before paging and never relies on the size of a remote candidate shortlist.
"""
import json
import re
import time
import knowledge_ledger as k
from world_entities import CANONICAL, lookup, key
from claim_corrections import active_clause
from entity_read import project_search
from scene_modality import project_content


def scope(c, term, at, known):
    if not term:
        return None, 'all'
    if not term.strip() or len(term.strip())>120:
        return [],'unresolved'
    # Resolve against existing identifiers and labels only. The timeline
    # never treats similar names as one entity.
    active,params=active_clause(c,known)
    visible={v for row in c.execute(f"""SELECT entity_id,
          CASE WHEN semantics='entity-relation-hypothesis' THEN json_extract(value_json,'$.targetEntity') END
          FROM assertion a WHERE valid_from<=? AND recorded_at<=? AND {active}""",(at,known,*params))
             for v in row if v is not None}
    exact=[r for r in lookup(c,term) if r['id'] in visible]
    if exact:
        return sorted(r['id'] for r in exact), 'exact' if len(exact)==1 else 'ambiguous-name'
    if term.startswith(('entity:','pin:')):
        return [],'unresolved'
    words=key(term).split()
    rows=c.execute('SELECT id,label FROM entity WHERE kind IN (?,?,?)',CANONICAL)
    ids=[r['id'] for r in rows if r['id'] in visible and all(word in key(r['label']) for word in words)]
    return sorted(ids),'matching-labels' if ids else 'unresolved'


def page(c,args,asof,limit):
    at=k.stamp(asof)
    known=k.stamp(args['knownAt']) if args.get('knownAt') else time.time()
    offset=args.get('offset',0)
    if type(offset) is not int or offset<0:
        raise ValueError('offset')
    tokens=list(dict.fromkeys(re.findall(r'\w+',args['query'],flags=re.UNICODE)))
    expr=' OR '.join('"'+t+'"' for t in tokens)
    names,match=scope(c,args.get('entity'),at,known)
    active,bindings=active_clause(c,known)
    where=["kb_fts MATCH ?",f"""(
          (f.category='assertion' AND a.valid_from<=? AND a.recorded_at<=? AND {active})
       OR (f.category='episode' AND ep.end<=? AND e.recorded_at<=?)
    )"""]
    values=[expr,at,known,*bindings,at,known]
    sensor=args.get('source')
    if sensor:
        # A source filter selects records tied to that input. It does not
        # attribute the whole text of a joint observation to a single source.
        def recorded_by(data):
            meta=json.loads(data or '{}')
            if not isinstance(meta,dict):return 0
            f=meta.get('frame') or meta
            target=meta.get('targetSource')
            if target:return int(sensor==target)
            views=f.get('views') or []
            q=meta.get('question')
            i=q.get('imageIndex') if isinstance(q,dict) else None
            if type(i) is int and len(views)>1:
                return int(0<=i<len(views) and views[i].get('source')==sensor)
            support={v.get('source') for v in views if isinstance(v,dict)}
            support.update(t for t in f.get('sources') or [] if isinstance(t,str))
            if isinstance(f.get('audioCoverage'),dict):support.add(f['audioCoverage'].get('source'))
            return int(sensor==f.get('source') or sensor in support)
        c.create_function('recorded_by',1,recorded_by,deterministic=True)
        where.append("""((f.category='assertion' AND EXISTS(
            SELECT 1 FROM assertion_evidence ae JOIN evidence es ON es.id=ae.evidence_id
            WHERE ae.assertion_id=a.id AND es.observed_at<=? AND es.recorded_at<=? AND recorded_by(es.metadata)))
            OR (f.category='episode' AND recorded_by(e.metadata)))""")
        values.extend([at,known])
    if names is not None:
        where.append("""f.category='assertion' AND
            (a.entity_id IN (SELECT value FROM json_each(?)) OR
             (a.semantics='entity-relation-hypothesis' AND
              json_extract(a.value_json,'$.targetEntity') IN (SELECT value FROM json_each(?))))""")
        values.extend([json.dumps(names),json.dumps(names)])
    for field,clause in [('since','coalesce(a.valid_from,ep.end)>=?'),
                         ('until','coalesce(a.valid_from,ep.start)<=?')]:
        if args.get(field):
            where.append(clause)
            values.append(k.stamp(args[field]))
    sql="""SELECT f.ref,f.category,f.content,a.entity_id
        FROM kb_fts f
        LEFT JOIN assertion a ON f.category='assertion' AND a.id=f.ref
        LEFT JOIN episode ep ON f.category='episode' AND ep.id=f.ref
        LEFT JOIN evidence e ON e.id=ep.id
        WHERE """+' AND '.join(where)+"""
        ORDER BY coalesce(a.valid_from,ep.end) DESC,f.ref,f.category LIMIT ? OFFSET ?"""
    hits=c.execute(sql,(*values,limit+1,offset)).fetchall() if tokens and names!=[] else []
    result=[]
    cached={}
    for hit in hits[:limit]:
        item={key:hit[key] for key in ('ref','category','content')}
        if hit['category']=='assertion':
            owner=hit['entity_id']
            if owner not in cached:
                cached[owner]={a['id']:a for a in k.current(c,owner,at,known)}
            item['assertion']=cached[owner][hit['ref']]
        else:
            item['evidence']=dict(c.execute("""SELECT source_kind,source_id,receipt_sha,
                observed_at,recorded_at FROM evidence WHERE id=?""",(hit['ref'],)).fetchone())
        result.append(project_content(item))
    project_search(c,result,at,known)
    more=len(hits)>limit
    return {'kind':'search','status':'ok','mode':'keyword-history','result':result,
            'asof':k.iso(at),'knownAt':k.iso(known),'offset':offset,'hasMore':more,
            'nextOffset':offset+limit if more else None,
            'nextPage':{**args,'limit':limit,'asof':k.iso(at),'knownAt':k.iso(known),
                        'offset':offset+limit} if more else None,
            'entityFilter':match,
            **({'sourceFilter':sensor,'sourceScope':'Records citing this input, including joint answers. Use scenes with source and query for source-scoped description text.'} if sensor else {}),
            'note':'Latest matching observations first. Labels can match different subjects. Includes direct claims and incoming relationships. An empty page does not establish absence.'}
