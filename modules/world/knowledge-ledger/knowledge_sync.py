"""Incremental indexing from immutable native decision evidence; no source writes."""
import argparse, json, pathlib, re, sqlite3, sys, time
import knowledge_ledger as k
def pending(c,src,source,limit):
    """Next ordered receipt IDs without the raw judgment linked in this ledger."""
    key=str(source.resolve())
    old=c.execute('SELECT last_rowid,last_receipt_id FROM native_decision_cursor WHERE source=?',(key,)).fetchone()
    cursor=old['last_rowid'] if old else 0
    if cursor:
        anchor=src.execute('SELECT id FROM decision_evidence WHERE rowid=?',(cursor,)).fetchone()
        if not anchor or anchor[0]!=old['last_receipt_id']:
            cursor=0
    batch=src.execute('SELECT rowid,id FROM decision_evidence WHERE rowid>? ORDER BY rowid LIMIT ?',
                      (cursor,limit)).fetchall()
    if not batch:
        return [],[]
    ids=[r['id'] for r in batch]
    # A pin or proposal can import its own citation without indexing the raw
    # decision. Existence of that evidence row alone does not mean completion.
    if k.trigraph_mode(c):
        done={r[0] for r in c.execute("SELECT source_id FROM evidence WHERE source_kind='decision_evidence' AND source_id IN (SELECT value FROM json_each(?))",(json.dumps(ids),))}
        return batch,[ref for ref in ids if ref not in done]
    done={r[0] for r in c.execute("""SELECT e.source_id FROM evidence e
        WHERE e.source_kind='decision_evidence' AND e.source_id IN (SELECT value FROM json_each(?))
          AND EXISTS(SELECT 1 FROM assertion_evidence ae JOIN assertion a ON a.id=ae.assertion_id
                     WHERE ae.evidence_id=e.id AND a.semantics='frame-hypothesis')""",
        (json.dumps(ids),))}
    return batch,[ref for ref in ids if ref not in done]


def advance(c,src,source,limit):
    batch,missing=pending(c,src,source,limit)
    if missing and k.decision_import(c,source,missing)!=len(missing):
        raise ValueError('native evidence repair incomplete')
    if batch:
        c.execute("""INSERT INTO native_decision_cursor VALUES(?,?,?,?)
            ON CONFLICT(source) DO UPDATE SET last_rowid=excluded.last_rowid,
            last_receipt_id=excluded.last_receipt_id,updated_at=excluded.updated_at""",
            (str(source.resolve()),batch[-1]['rowid'],batch[-1]['id'],time.time()))
    return {'status':'ok','checked':len(batch),'repaired':len(missing),'ids':missing}

def sync(db,source,ids=None,repair_limit=None):
    if not source.is_file():return {'status':'unavailable','imported':0,'note':'Native evidence source not created yet.'}
    if not db.is_file():raise ValueError('derived store unavailable')
    if ids is not None:
        if not isinstance(ids,list) or not 1<=len(ids)<=16 or any(not isinstance(x,str) or not re.fullmatch('[a-f0-9]{64}',x) for x in ids):raise ValueError('invalid native evidence receipt IDs')
        ids=list(dict.fromkeys(ids))
    elif type(repair_limit)!=int or not 1<=repair_limit<=64:raise ValueError('bounded repair limit')
    c=sqlite3.connect(db.resolve().as_uri()+'?mode=rw',uri=True,timeout=2)
    c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=on')
    src=k.ro(source)
    try:
        c.execute('BEGIN IMMEDIATE')
        c.execute('CREATE TABLE IF NOT EXISTS native_decision_cursor(source TEXT PRIMARY KEY,last_rowid INTEGER NOT NULL,last_receipt_id TEXT,updated_at REAL NOT NULL)')
        if ids is None:
            report=advance(c,src,source,repair_limit)
            c.commit()
            return {'status':'indexed','imported':report['repaired'],'checked':report['checked'],
                    'evidenceIds':report['ids'],'mode':'bounded-cursor-repair'}
        expected=set(ids)
        actual={r[0] for r in src.execute("SELECT id FROM decision_evidence WHERE id IN (SELECT value FROM json_each(?))",(json.dumps(ids),))}
        if actual!=expected:raise ValueError('native receipt unavailable')
        n=k.decision_import(c,source,ids)
        if n!=len(ids):raise ValueError('native evidence indexing incomplete')
        # Ordered catch-up is separate from exact-ID success. If an older
        # receipt cannot be imported, leave the cursor before it and preserve
        # the current import. Never skip a failed or out-of-order write.
        c.execute('SAVEPOINT catchup')
        try:
            report=advance(c,src,source,64)
        except Exception as exc:
            c.execute('ROLLBACK TO catchup')
            report={'status':'deferred','error':type(exc).__name__}
        c.execute('RELEASE catchup')
        c.commit()
        return {'status':'indexed','imported':n,'mode':'exact-native-receipts',
                'evidenceIds':ids,'catchup':report,
                'note':'Typed native decisions remain historical model hypotheses.'}
    except:
        c.rollback();raise
    finally:src.close();c.close()
def main():
    p=argparse.ArgumentParser();p.add_argument('--db',type=pathlib.Path,required=True);p.add_argument('--source',type=pathlib.Path,required=True)
    g=p.add_mutually_exclusive_group(required=True);g.add_argument('--ids');g.add_argument('--repair-limit',type=int)
    a=p.parse_args()
    try:print(k.enc(sync(a.db,a.source,json.loads(a.ids) if a.ids else None,a.repair_limit)))
    except Exception as e:print(k.enc({'status':'error','error':type(e).__name__}));sys.exit(1)
if __name__=='__main__':main()


