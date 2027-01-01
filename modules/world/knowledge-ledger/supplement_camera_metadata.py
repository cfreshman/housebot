"""Add only missing camera projection metadata from matched native decisions.

Emits IDs, digests and field paths, never media, model text or tool arguments.
Both archived timestamps and signed actor metadata remain untouched.
"""
from collections import Counter
from contextlib import closing
import argparse
import json
import sqlite3
import knowledge_ledger as k


def candidate(c,row):
    record=json.loads(row['receipt'])
    k.verify_native(record,row['id'])
    receipt_sha=k.digest(record)
    eid=k.digest(['decision_evidence',row['id'],receipt_sha])
    old=c.execute("""SELECT id,source_id,receipt_sha,observed_at,recorded_at,metadata
        FROM evidence WHERE id=? AND source_kind='decision_evidence'
          AND source_id=? AND receipt_sha=?""",(eid,row['id'],receipt_sha)).fetchone()
    if not old:
        raise ValueError('matching indexed receipt unavailable')
    info=json.loads(old['metadata'])
    before=k.digest(info)
    paths=k.supplement_projection(info,k.decision_metadata(record),camera_only=True)
    if not paths:
        return None
    # Reconstruction invariant: removing exactly the new keys must restore
    # the preexisting data, including unknown and nested extension fields.
    augmented=k.enc(info)
    restored=json.loads(augmented)
    for path in paths:
        part=restored
        for name in path[:-1]:
            part=part[name]
        del part[path[-1]]
    if k.digest(restored)!=before:
        raise ValueError('non-additive projection')
    return (old,augmented,{'id':eid,'source':row['id'],'digest':receipt_sha,
                           'before':before,'after':k.digest(info),'paths':paths})


def migrate(db,source,report):
    totals=Counter()
    fields=Counter()
    with closing(k.ro(source)) as native, closing(sqlite3.connect(
            db.resolve().as_uri()+'?mode=rw',uri=True,timeout=2)) as c:
        c.row_factory=sqlite3.Row
        end=native.execute("SELECT max(rowid) FROM decision_evidence").fetchone()[0] or 0
        cursor=0
        with report.open('x',encoding='utf-8') as log:
            while cursor<end:
                rows=native.execute("""SELECT rowid,id,receipt FROM decision_evidence
                    WHERE rowid>? AND rowid<=? ORDER BY rowid LIMIT 24""",(cursor,end)).fetchall()
                if not rows:
                    break
                cursor=rows[-1]['rowid']
                changes=[]
                for r in rows:
                    totals['scanned']+=1
                    try:
                        item=candidate(c,r)
                    except (ValueError,TypeError,KeyError,IndexError) as error:
                        totals['skipped']+=1
                        log.write(k.enc({'source':r['id'],'failure':type(error).__name__})+'\n')
                        continue
                    if item:
                        changes.append(item)
                if not changes:
                    continue
                saved=[]
                with c:
                    c.execute("BEGIN IMMEDIATE")
                    for old,augmented,change in changes:
                        count=c.execute("""UPDATE evidence SET metadata=?
                            WHERE id=? AND source_id=? AND receipt_sha=? AND observed_at=?
                              AND recorded_at=? AND metadata=?""",(augmented,*tuple(old))).rowcount
                        if count:
                            saved.append((old,change))
                        else:
                            totals['concurrent']+=1
                # Verify the committed IDs, both times and the entire projection.
                for old,change in saved:
                    current=c.execute("""SELECT id,source_id,receipt_sha,observed_at,recorded_at,metadata
                        FROM evidence WHERE id=?""",(old['id'],)).fetchone()
                    if not current or tuple(current)[:5]!=tuple(old)[:5] or k.digest(json.loads(current['metadata']))!=change['after']:
                        raise ValueError('post-commit mismatch for '+old['id'])
                    log.write(k.enc(change)+'\n')
                    totals['verified']+=1
                    fields.update(p[-1] for p in change['paths'])
                log.flush()
    return {'counts':totals,'fields':fields,'throughRow':end}


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--db',type=k.P,required=True)
    ap.add_argument('--source',type=k.P,required=True)
    ap.add_argument('--report',type=k.P,required=True)
    args=ap.parse_args()
    print(k.enc(migrate(args.db,args.source,args.report)))
