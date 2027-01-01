"""Latest claims per property and directed neighbor for a page of names.
Read the canonical assertion by ID for full context and evidence.
"""
import json
import knowledge_ledger as k
from claim_corrections import active_clause
from entity_read import entity_overview, _GRAPH, _short
from knowledge_relations import SEMANTICS
from proposal_context import end_view
from world_entities import CANONICAL


def page(c,args,asof,limit):
    inventory=entity_overview(c,args,limit,asof)
    at=k.stamp(inventory['asof'])
    known=k.stamp(inventory['knownAt'])
    rows={}
    for h in inventory['result']:
        entry={f:h[f] for f in ('entityId','entityType','name')}
        entry.update(properties=[],links=[])
        if h.get('registration'):
            entry['registration']=h['registration']
        if h.get('placement'):
            entry['placement']=h['placement']['category']
        rows[h['entityId']]=entry
    # Leave the full question and evidence requirements on focused reads.
    # A pending issue documents a knowledge gap, not an instruction to remeasure.
    from open_questions import pending
    for question in pending(c,at,known):
        owner=rows.get(question['entityId'])
        if owner is not None:
            owner['openQuestionCount']=owner.get('openQuestionCount',0)+1

    active,extra=active_clause(c,known)
    graph=_GRAPH.format(active=active)
    filters=(*CANONICAL,SEMANTICS,at,known,*extra)
    ids=k.enc(list(rows))
    # The label inventory and both summaries use one read transaction.
    # One representative per property leaves every context intact in entity.
    observations=c.execute(graph+"""
      , ranked AS (
          SELECT *,row_number() OVER (
            PARTITION BY entity_id,property_key(predicate)
            ORDER BY valid_from DESC,recorded_at DESC,id
          ) AS ordinal,
          count(*) OVER (PARTITION BY entity_id,property_key(predicate)) AS claim_count
          FROM visible WHERE semantics='model-consolidation-hypothesis'
            AND entity_id IN (SELECT value FROM json_each(?))
      )
      SELECT r.id,r.entity_id,r.predicate,r.valid_from,r.claim_count,a.value_json
      FROM ranked r JOIN assertion a ON a.id=r.id WHERE r.ordinal=1
      ORDER BY r.valid_from DESC,r.id
    """,(*filters,ids))
    submitted=c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='proposal_submission'").fetchone()
    for r in observations:
        field={'predicate':r['predicate'],'summary':_short(json.loads(r['value_json'])),
               'through':k.iso(r['valid_from']),'claims':r['claim_count'],'assertionId':r['id']}
        if submitted:
            t=c.execute("""SELECT timing_json FROM proposal_submission WHERE assertion_id=?
                           AND recorded_at<=? ORDER BY recorded_at,writer_key LIMIT 1""",
                        (r['id'],known)).fetchone()
            if t:
                timing=json.loads(t[0])
                forecast=timing.get('forecast') or {}
                field.update(end_view(timing,at))
                if forecast.get('expectation'):
                    field['prediction']=_short(forecast['expectation'].get('prediction'))
                if forecast.get('expectedExpiryAt'):
                    field['expectedExpiryAt']=forecast['expectedExpiryAt']
        rows[r['entity_id']]['properties'].append(field)
    links=c.execute(graph+"""
        SELECT l.id,l.owner,l.peer,n.label,l.direction,l.valid_from,a.predicate,
               a.value_json AS timing
        FROM links l JOIN names n ON n.id=l.peer JOIN assertion a ON a.id=l.id
        WHERE l.owner IN (SELECT value FROM json_each(?))
        ORDER BY l.valid_from DESC,l.id
    """,(*filters,ids))
    for link in links:
        field={'direction':link['direction'],'predicate':link['predicate'],
               'neighbor':link['label'],'neighborId':link['peer'],
               'through':k.iso(link['valid_from']),'assertionId':link['id']}
        field.update(end_view(json.loads(link['timing']),at))
        rows[link['owner']]['links'].append(field)
    more=inventory['hasMore']
    nextpage={**args,'offset':inventory['nextOffset'],'limit':limit,
              'knownAt':inventory['knownAt'],'asof':inventory['asof']} if more else None
    order='recent-first'
    return {'status':'ok','kind':'index','order':order,'result':list(rows.values()),
            'asof':inventory['asof'],'knownAt':inventory['knownAt'],
            'total':inventory['total'],'offset':inventory['offset'],
            'hasMore':more,'nextOffset':inventory['nextOffset'],'nextPage':nextpage,
            'note':'Newest hypotheses across contexts, by observation time. Counts are claims, not independent confirmations. An incoming relation starts at the neighbor. Use assertion with assertionId for evidence, entity for revisions, questions with entityId for unresolved details.'}
