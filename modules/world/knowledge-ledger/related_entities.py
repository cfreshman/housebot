"""Read-only candidate retrieval using the named graph at one knowledge cutoff.

The ranking is for inspection. No name, physical pin or relationship is merged.
Only stored properties of named subjects contribute words. A disclosure about
a scene containing many objects cannot stand in for an identification.
"""
import collections
import json
import math
import re
import unicodedata

import knowledge_ledger as k
from claim_corrections import active_clause
from knowledge_relations import SEMANTICS, property_key
from world_entities import CANONICAL, entity_type


def words(text):
    if not isinstance(text, str):
        return set()
    tokens = re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', text).casefold())
    return {t for t in tokens if not t.isdecimal()}


def candidates(c, *, query, at, known, limit, subject=None, kind=None, historical=False,
               offset=0, exclude=()):
    """Rank same-type neighbors by separate, explainable retrieval channels."""
    from entity_read import _short
    active, bindings = active_clause(c, known)
    names = {r['id']:r for r in c.execute(
        "SELECT id,kind,label FROM entity WHERE kind IN (?,?,?)", CANONICAL)}
    if subject is not None and subject not in names:
        return []
    tokens = {ident:words(r['label']) for ident,r in names.items()}
    terms, predicates = collections.defaultdict(set), collections.defaultdict(set)
    evidence, neighbors = collections.defaultdict(set), collections.defaultdict(set)
    sources = collections.defaultdict(set)
    newest, visible = {}, set()
    rows = c.execute(f"""
        SELECT a.id,a.entity_id,a.predicate,a.semantics,a.valid_from,
               CASE WHEN a.semantics=? THEN json_extract(a.value_json,'$.targetEntity') END AS target,
               CASE WHEN a.semantics='model-consolidation-hypothesis' THEN a.value_json END AS claim,
               e.id AS evidence_id,
               CASE WHEN e.source_kind='decision_evidence'
                    AND json_extract(e.metadata,'$.source') IN ('selected-images','local-clip')
                    AND json_extract(e.metadata,'$.targetSource') IS NULL
                    THEN e.metadata END AS decisionMetadata,
               coalesce(json_extract(e.metadata,'$.targetSource'),json_extract(e.metadata,'$.source')) AS source
        FROM entity n JOIN assertion a ON a.entity_id=n.id
        LEFT JOIN assertion_evidence ae ON ae.assertion_id=a.id
        LEFT JOIN evidence e ON e.id=ae.evidence_id AND e.observed_at<=? AND e.recorded_at<=?
        WHERE n.kind IN (?,?,?) AND a.valid_from<=? AND a.recorded_at<=? AND {active}
        ORDER BY a.valid_from DESC,a.recorded_at DESC,a.id
    """,(SEMANTICS,at,known,*CANONICAL,at,known,*bindings))
    seen = set()
    for r in rows:
        ident, target = r['entity_id'],r['target']
        visible.add(ident)
        if r['evidence_id']:
            evidence[ident].add(r['evidence_id'])
        sensor=(k.observation_target(json.loads(r['decisionMetadata']))[0]
                if r['decisionMetadata'] else r['source'])
        if isinstance(sensor,str) and sensor:
            sources[ident].add(sensor)
        if r['id'] in seen:
            continue
        seen.add(r['id'])
        if target in names:
            visible.add(target)
            neighbors[ident].add((property_key(r['predicate']),target,'outgoing'))
            neighbors[target].add((property_key(r['predicate']),ident,'incoming'))
        if not r['claim']:
            continue
        pred = property_key(r['predicate'])
        if pred in predicates[ident]:
            continue
        predicates[ident].add(pred)
        summary = _short(json.loads(r['claim']))
        terms[ident].update(words(summary))
        if ident not in newest:
            newest[ident] = {'assertionId':r['id'],'predicate':r['predicate'],
                             'observedAt':k.iso(r['valid_from']),'summary':summary}
    if historical:
        from world_entities import registered_names
        visible.update(registered_names(c,at,known))
    if historical and subject is not None and subject not in visible:
        return []
    if subject is not None:
        kind=entity_type(names[subject])
    pool = [ident for ident,r in names.items()
            if (not historical or ident in visible) and (not kind or entity_type(r)==kind)]
    if not pool:
        return []
    freq=collections.Counter(term for ident in pool for term in tokens[ident] | terms[ident])
    # Weighted Jaccard downweights terms common throughout this particular home.
    def weight(xs):
        return sum(math.log((len(pool)+1)/(1+freq[x])) for x in sorted(xs))
    def overlap(left,right):
        denom=weight(left|right)
        return weight(left&right)/denom if denom else 0.0
    focus = tokens[subject] if subject else words(query)
    excluded = set(exclude) | {subject}
    found=[]
    for ident in pool:
        if ident in excluded:
            continue
        label = tokens[ident]
        common = focus & label
        in_description = (focus & terms[ident]) | (label & terms[subject])
        shared_links = neighbors[ident] & neighbors[subject]
        shared_receipts = evidence[ident] & evidence[subject]
        same_properties = predicates[ident] & predicates[subject]
        # Independent ordering signals. Shared camera or generic predicate
        # alone cannot create a suggestion. Scores are never probabilities.
        signals=(overlap(focus,label),
                 max(overlap(focus,terms[ident]),overlap(label,terms[subject])),
                 len(shared_links)/max(1,len(neighbors[ident]|neighbors[subject])),
                 len(shared_receipts)/max(1,len(evidence[ident]|evidence[subject])))
        if not any(signals):
            continue
        reasons={}
        if common:
            reasons['nameWords']=sorted(common)
        if in_description:
            reasons['descriptionWords']=sorted(in_description,key=lambda t:(freq[t],t))[:5]
        if shared_links:
            reasons['commonLinks']=[{'predicate':p,'neighbor':names[n]['label'],'direction':d}
                                    for p,n,d in sorted(shared_links)[:3]]
        if shared_receipts:
            reasons['sharedReceiptCount']=len(shared_receipts)
            reasons['exampleEvidenceId']=min(shared_receipts)
        if same_properties:
            reasons['commonProperties']=sorted(same_properties)[:3]
        if sources[subject]&sources[ident]:
            reasons['sharedSources']=sorted(sources[subject]&sources[ident])
        row=names[ident]
        found.append((sum(signals),{'entityId':ident,'name':row['label'],
                      'entityType':entity_type(row),'overlap':reasons,
                      'latestProperty':newest.get(ident)}))
    found.sort(key=lambda item:(-item[0],item[1]['entityId']))
    return [item for _,item in found[offset:offset+limit]]


def related_page(c,args,limit,asof):
    from knowledge_relations import ts
    from world_entities import resolve_id
    import time
    at=ts(asof)
    known=ts(args['knownAt']) if args.get('knownAt') else time.time()
    offset=args.get('offset',0)
    if type(offset) is not int or offset<0:
        raise ValueError('offset')
    if bool(args.get('entity')) == bool(args.get('query')):
        raise ValueError('choose one entity or name query')
    subject=resolve_id(c,args['entity']) if args.get('entity') else None
    query=args.get('query') or args.get('entity')
    rows=candidates(c,query=query,subject=subject,at=at,known=known,limit=limit+1,
                    historical=bool(args.get('asof') or args.get('knownAt')),
                    offset=offset,kind=args.get('entityType'))
    return {'kind':'related','status':'ok','result':rows[:limit],
            'asof':k.iso(at),'knownAt':k.iso(known),'offset':offset,
            'hasMore':len(rows)>limit,'nextOffset':offset+limit if len(rows)>limit else None,
            'note':'Inspect related records before choosing an ID. Overlap may come from different objects in one scene. No identity merge or new observation occurred.'}
