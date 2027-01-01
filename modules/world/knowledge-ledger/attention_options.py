"""Optional selection from real gaps in the current semantic register.

The catalog is not a task queue. These are examples of unexamined priorities
drawn from it, with no claim that a particular view can answer the question.
"""
from contextlib import closing
from pathlib import Path
import sqlite3
import knowledge_ledger as ledger
from claim_corrections import active_clause


def _scores(c,known):
    db=next((p for _,label,p in c.execute("pragma database_list")if label=='main' and p),None)
    if not db:return {}
    path=Path(db).with_name('entity-priorities-v1.sqlite')
    if not path.is_file():return {}
    import datetime as dt
    # Assessment timestamps are UTC with millisecond precision.
    cutoff=dt.datetime.fromtimestamp(known,dt.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
    with closing(ledger.ro(path)) as scores:
        scores.execute('pragma busy_timeout=100')
        return dict(scores.execute("""SELECT a.entity_id,a.importance FROM assessment a JOIN (
          SELECT entity_id,max(seq) AS seq FROM assessment WHERE recorded_at<=? GROUP BY entity_id) b ON a.seq=b.seq""",
          (cutoff,)))


def options(c,agent,run,at,known,limit=3):
    if not agent or not run:return
    active,params=active_clause(c,known)
    # Count this agent's conclusions without double counting a repeated write.
    rows=c.execute(f"""SELECT DISTINCT a.id,a.entity_id,a.predicate,a.semantics,a.recorded_at,
        coalesce(json_extract(a.value_json,'$.verdict'),json_extract(a.value_json,'$.detail.verdict')) AS verdict
        FROM assertion a JOIN proposal_submission s ON s.assertion_id=a.id
        WHERE json_extract(s.actor_json,'$.kind')='scheduled'
        AND json_extract(s.actor_json,'$.agent')=? AND json_extract(s.actor_json,'$.run')=?
        AND s.recorded_at<=? AND a.recorded_at<=? AND a.valid_from<=? AND {active}
        ORDER BY a.recorded_at DESC,a.id""",(agent,run,known,known,at,*params)).fetchall()
    if not rows:return
    subjects={r['entity_id'] for r in rows}
    seen={(r['entity_id'],r['predicate']) for r in rows}
    latest=rows[0]
    if latest['verdict']!='limit' and len(seen)==len(rows):return
    scores=_scores(c,known)
    choices=[]
    # Existing, discoverable identities only. A lack of any active pin is
    # sufficient to offer a search, never evidence of physical presence.
    for e in c.execute(f"""SELECT e.id,e.label FROM entity e WHERE e.kind IN ('physical-entity','spatial-pin')
        AND EXISTS(SELECT 1 FROM assertion a WHERE a.entity_id=e.id AND a.recorded_at<=?
          AND a.valid_from<=? AND {active})
        AND NOT EXISTS(SELECT 1 FROM assertion a WHERE a.entity_id=e.id AND a.recorded_at<=?
          AND a.valid_from<=? AND a.semantics='named-spatial-pin' AND {active}
          AND NOT EXISTS(SELECT 1 FROM relation r JOIN assertion s ON s.id=r.source_id
              WHERE r.target_id=a.id AND r.kind='revises-spatial-pin' AND s.entity_id=a.entity_id
                AND s.valid_from<=? AND s.recorded_at<=?))""",
          (known,at,*params,known,at,*params,at,known)):
        ident=e['id']
        if ident in subjects:continue
        choices.append(dict(name=e['label'],entityId=ident,importance=scores.get(ident,50),rated=ident in scores))
    choices.sort(key=lambda v:(-v['importance'],v['name'].casefold(),v['entityId']))
    return dict(thisRun={'claims':len(rows),'subjects':len(subjects),'properties':len(seen),
                         'reportedLimits':sum(r['verdict']=='limit' for r in rows)},
        choices=choices[:limit],unplacedOutsideThisRun=len(choices),
        meaning='Other important catalog entries with claims and no pin, outside this run’s filings. These are hypotheses. Consider one, or survey a view for something missing entirely. Revisit a limit when the evidence could change the answer.')
        

def after_write(c,result,now):
    if (result.get('commitCheck')or{}).get('status')!='matched' or result.get('duplicate'):return
    row=c.execute("""SELECT json_extract(actor_json,'$.agent'),json_extract(actor_json,'$.run') FROM proposal_submission
      WHERE assertion_id=? AND recorded_at<=? AND json_extract(actor_json,'$.kind')='scheduled'
      ORDER BY recorded_at DESC LIMIT 1""",(result.get('assertionId'),now)).fetchone()
    if row:return options(c,*row,now,now)
