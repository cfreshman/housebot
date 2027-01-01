"""Count the actual parent images used for a physical entry's cited judgments.

This is an evidence inventory. An assertion can cite a neighbor or a failed
search. Neither repetition nor a distinct timestamp certifies a sighting.
"""
from collections import defaultdict
from contextlib import closing
from pathlib import Path
import json
import re
import sqlite3

from decision_views import selected_view
from knowledge_ledger import verify_native, digest, ro, stamp, enc
from claim_corrections import active_clause
from placement_receipt import visible_prior
from sample_lineage import us


def _citations(conn,entity,at,known):
    live,args=active_clause(conn,known)
    pins=list(conn.execute(f"""SELECT a.id FROM assertion a WHERE a.entity_id=?
        AND a.semantics='named-spatial-pin' AND a.valid_from<=? AND a.recorded_at<=? AND {live}""",
        (entity,at,known,*args)))
    old=visible_prior(conn,pins,known)
    return conn.execute(f"""SELECT a.id AS claim,e.id AS evidence,e.source_id AS native,e.receipt_sha
        FROM assertion a JOIN assertion_evidence d ON d.assertion_id=a.id JOIN evidence e ON e.id=d.evidence_id
        WHERE a.entity_id=? AND a.semantics IN
            ('model-consolidation-hypothesis','entity-relation-hypothesis','named-spatial-pin')
          AND a.valid_from<=? AND a.recorded_at<=? AND e.observed_at<=? AND e.recorded_at<=?
          AND {live} AND a.id NOT IN (SELECT value FROM json_each(?)) AND e.source_kind='decision_evidence'
        ORDER BY a.recorded_at DESC,a.id,d.evidence_id""",(entity,at,known,at,known,*args,enc(sorted(old))))


def _image(row,doc,allowed,at,known):
    key=row['native']
    verify_native(doc,key)
    if digest(doc)!=row['receipt_sha'] or digest(['decision_evidence',key,row['receipt_sha']])!=row['evidence']:
        return None
    if stamp(doc['receivedAt'])>known or stamp(doc['observedAt'])>at:return None
    frame=doc['frame']
    if frame.get('audioCoverage')or frame.get('videoTimeline')or frame.get('requestedRange'):return None
    views=frame.get('views')or[frame]
    sources={v['source']for v in views}
    sources.update(frame.get('sources')or[])
    sources.update((frame.get('referenceInputs')or{}).get('sources')or[])
    if not sources or not sources<=allowed or any(stamp(v['observedAt'])>at for v in views):return None
    v=selected_view(doc,None)
    if not v or not v.get('width') or not v.get('height') or v.get('annotated'):return None
    fmt=(v.get('derivation')or{}).get('format')or v.get('format')
    if fmt in ('time-union','map','overlay')or (v.get('derived')and fmt!='crop'):return None
    h=v.get('parentSha256') or (v.get('sha256')if not v.get('region')else None)
    if not (isinstance(h,str)and re.fullmatch('[a-f0-9]{64}',h)):return None
    return (v['source'],us(v['observedAt']),h),v['observedAt'],sources


def evidence_summary(conn,state,entity,allowed,asof,known_at):
    from claim_artifacts import grants
    from sensory_workspace import config
    scope=set(allowed)&set(grants());at=stamp(asof);known=stamp(known_at)
    if not scope:return None
    rows={}
    for row in _citations(conn,entity,at,known):
        rows.setdefault(row['native'],row)
    if not rows:return None
    cfg=config()
    stores=[cfg.get('evidenceDb')]+[b.get('evidenceDb')for b in (cfg.get('backends')or{}).values()]
    groups={};seen=set();authorized=set()
    for path in dict.fromkeys(stores):
        if not path or not Path(path).is_file():continue
        pending=sorted(rows.keys()-seen)
        if not pending:break
        # Release the read lock before checking each receipt. Process bounded
        # batches until the complete authorized evidence list has been read.
        for begin in range(0,len(pending),32):
            with closing(ro(Path(path)))as db:
                documents=db.execute("""SELECT id,receipt FROM decision_evidence
                     WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id""",(enc(pending[begin:begin+32]),)).fetchall()
            for key,blob in documents:
                seen.add(key)
                try:
                    sample=_image(rows[key],json.loads(blob),scope,at,known)
                except (KeyError,TypeError,AttributeError,ValueError,IndexError,ArithmeticError):
                    continue
                if sample is None:continue
                identity,original,sources=sample;authorized.update(sources)
                group=groups.setdefault(identity,dict(source=identity[0],observedAt=original,decisions=[]))
                group['decisions'].append(key)
    if not groups:return None
    by_source=defaultdict(list)
    for identity,g in sorted(groups.items()):by_source[g['source']].append(g)
    ranges=[dict(source=src,first=seq[0]['observedAt'],last=seq[-1]['observedAt'],
                 parentImages=len(seq),decisions=sum(len(g['decisions'])for g in seq))
            for src,seq in by_source.items()]
    counts=[len(g['decisions'])for g in groups.values()]
    return dict(decisions=sum(counts),parentImages=len(groups),multipleJudgments=sum(n>1 for n in counts),
        sources=sorted(authorized),byCamera=ranges,
        basis='Cited still judgments grouped by camera, exact parent image and recorded time. Includes searches and context. Counts do not establish visibility, independent sightings or continuity.')
