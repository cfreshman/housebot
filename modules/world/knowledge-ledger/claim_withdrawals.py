"""Withdraw a named interpretation without making a replacement observation."""
import json
import sqlite3
import time

import knowledge_ledger as k
from claim_corrections import CorrectionError, _named_claim


_CREATE = """
CREATE TABLE IF NOT EXISTS claim_withdrawal (
    assertion_id TEXT PRIMARY KEY NOT NULL REFERENCES assertion(id),
    recorded_at REAL NOT NULL,
    actor_json TEXT NOT NULL,
    reason TEXT NOT NULL,
    origin_json TEXT NOT NULL
)
"""


def exists(c):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='claim_withdrawal'").fetchone())


def withdrawn(c, ident):
    return exists(c) and bool(c.execute(
        'SELECT 1 FROM claim_withdrawal WHERE assertion_id=?', (ident,)).fetchone())


def history(c, at, known):
    if not exists(c):
        return {}
    rows = c.execute("""SELECT w.assertion_id,w.recorded_at,w.actor_json,w.reason,w.origin_json
        FROM claim_withdrawal w JOIN assertion a ON a.id=w.assertion_id
        WHERE a.valid_from<=? AND a.recorded_at<=? AND w.recorded_at<=?""", (at,known,known))
    return {ident: {'withdrawn':True, 'recordedAt':k.iso(when), 'actorContext':json.loads(actor),
                    'reason':reason, 'origin':json.loads(origin)}
            for ident,when,actor,reason,origin in rows}


def record(c, ident, reason, actor, *, origin=None):
    """Caller owns BEGIN IMMEDIATE shared by all proposal writers."""
    from claim_corrections import _exists
    if not c.in_transaction:
        raise RuntimeError('a proposal transaction is required')
    if not isinstance(actor,dict) or not isinstance(actor.get('agent'),str) or not actor['agent'].strip():
        raise CorrectionError('the withdrawal requires an attributed writer')
    if not isinstance(reason,str) or not reason.strip():
        raise CorrectionError('explain why the claim is unsupported')
    original = _named_claim(c,ident)
    if _exists(c) and c.execute('SELECT 1 FROM claim_correction WHERE prior_id=?',(ident,)).fetchone():
        raise CorrectionError('prior assertion was already corrected')
    c.execute(_CREATE)
    prior = c.execute('SELECT recorded_at,actor_json,reason,origin_json FROM claim_withdrawal WHERE assertion_id=?',
                      (ident,)).fetchone()
    if prior:
        when,writer,why,source=prior
    else:
        when,writer,why,source=max(time.time(),original),k.enc(actor),reason.strip(),k.enc(origin or {'kind':'direct-withdrawal'})
        c.execute('INSERT INTO claim_withdrawal(assertion_id,recorded_at,actor_json,reason,origin_json) VALUES(?,?,?,?,?)',
                  (ident,when,writer,why,source))
    return {'status':'withdrawn','assertionId':ident,'recordedAt':k.iso(when),'actorContext':json.loads(writer),
            'reason':why,'origin':json.loads(source),'duplicate':bool(prior),
            'note':'Only this interpretation was withdrawn. Other claims, source evidence and history remain. No contrary claim or observed ending was added.'}


def commit_check(path, result):
    from claim_corrections import active_clause
    ident=result['assertionId']
    detail={'kind':'assertion','assertionId':ident}
    c=None
    try:
        c=k.ro(path)
        c.execute('BEGIN')
        active,params=active_clause(c,time.time())
        row=c.execute(f"""SELECT w.recorded_at,w.actor_json,w.reason,w.origin_json,({active}) AS visible
                         FROM claim_withdrawal w JOIN assertion a ON a.id=w.assertion_id
                         WHERE w.assertion_id=?""", (*params,ident)).fetchone()
        ok=(row is not None and not row[4] and k.iso(row[0])==result['recordedAt']
            and json.loads(row[1])==result['actorContext'] and row[2]==result['reason']
            and json.loads(row[3])==result['origin'])
        return {'status':'matched' if ok else 'mismatch','read':detail,
                'scope':'Archived claim, withdrawal and exclusion from active claims.'}
    except Exception:
        return {'status':'unavailable','read':detail}
    finally:
        if c is not None:
            c.close()


def submit(path, action, actor):
    if not isinstance(action,dict) or set(action)!={'assertionId','reason'}:
        raise CorrectionError('supply the exact assertion identifier and reason to withdraw')
    c=sqlite3.connect(path.resolve().as_uri()+'?mode=rw',uri=True,timeout=5)
    try:
        c.execute('PRAGMA foreign_keys=on')
        c.execute('BEGIN IMMEDIATE')
        result=record(c,action['assertionId'],action['reason'],actor)
        c.commit()
    finally:
        c.close()
    result['commitCheck']=commit_check(path,result)
    return result
