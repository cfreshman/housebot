"""Incremental derived temporal index from actual living/daily event ledgers.
No source writes, media, inferred actions, or new model requests. Daily IDs remain canonical.
"""
import argparse,json,math,pathlib,sqlite3,time
import knowledge_ledger as k
P=pathlib.Path
KEYS=('trackerRunId','trackRunId','trackId','graphVersion','fromZoneId','toZoneId','sources','sourceObservationIds','registrationGenerations','matchedJoints','quality','eventStatus','frameReceiptIds','posture','observationIntervalOnly','coverageComplete','identityVerified')
HOME_KEYS=('id','kind','direction','portalId','anonymousTrack','beforeReceipts','afterReceipts','beforeOldOpticsReceipt','afterOldOpticsReceipts','cameraRegistrations','graphVersion','quality','countBefore','countAfter','countBasis','alreadyCountedByInsideObservation','observedAt','appliedAt','expectedCount','previousExpectedCount','basis','source','sourceObservationIds','fromCount','toCount','reason','reviewInterval','baselineCorrectionId')

def sync(db,living,daily,limit=512):
    if not all(p.is_file() for p in (db,living,daily)):return {'status':'unavailable','count':0}
    c=sqlite3.connect(db.resolve().as_uri()+'?mode=rw',uri=True,timeout=3);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=on')
    l=k.ro(living);d=k.ro(daily)
    try:
        c.execute('BEGIN IMMEDIATE')
        c.execute('CREATE TABLE IF NOT EXISTS living_event_cursor(source TEXT PRIMARY KEY,last_rowid INTEGER NOT NULL,last_event_id TEXT,updated_at REAL NOT NULL)')
        key=str(living.resolve());old=c.execute('SELECT * FROM living_event_cursor WHERE source=?',(key,)).fetchone();cursor=int(old['last_rowid']) if old else 0
        if k.trigraph_mode(c):
            # The existing event log remains authoritative. No parallel episode copy.
            last=l.execute('SELECT rowid,id FROM events ORDER BY rowid DESC LIMIT 1').fetchone()
            end=last[0] if last else 0
            if not old or end!=cursor or (last and last[1]!=old['last_event_id']):
                c.execute('INSERT OR REPLACE INTO living_event_cursor VALUES(?,?,?,?)',
                          (key,end,last[1] if last else None,time.time()))
            c.commit()
            return {'status':'indexed','mode':'trigraph-cursor-only','database':db.name,
                    'cursor':end,'count':0,'added':0,'refreshed':0}
        if cursor:
            match=l.execute('SELECT id FROM events WHERE rowid=?',(cursor,)).fetchone()
            if not match or match[0]!=old['last_event_id']:cursor=0
        rows=l.execute('SELECT rowid,id,type,status,start,end,source,sourceid,body,ingested FROM events WHERE rowid>? ORDER BY rowid LIMIT ?',(cursor,max(1,min(limit,1024)))).fetchall()
        added=refreshed=0
        for row in rows:
            body=json.loads(row['body']);start,end=float(row['start']),float(row['end'])
            if not (math.isfinite(start) and math.isfinite(end) and start<=end and body.get('id')==row['id'] and body.get('sourceEventId')==row['sourceid'] and body.get('status')==row['status'] and body.get('type')==row['type']):raise ValueError('living event receipt mismatch')
            normalized={'canonicalEventType':row['type'],'canonicalEventStatus':row['status'],'livingEventId':row['id'],'sourceEventId':row['sourceid'],'sourceIngestedAt':row['ingested'],'startAt':body['startAt'],'endAt':body['endAt'],'durationSeconds':body['durationSeconds'],'personIdentityEstablishedByEvent':False}
            if row['source']=='daily-event-ledger':
                raw=d.execute('SELECT id,kind,source,subject,start,end,body FROM events WHERE id=?',(row['sourceid'],)).fetchone()
                if not raw or abs(raw['start']-start)>.001 or abs(raw['end']-end)>.001:raise ValueError('original daily event mismatch')
                receipt=json.loads(raw['body']);ev=receipt.get('evidence') or {};meta={q:ev[q] for q in KEYS if q in ev};meta.update(normalized)
                # Preserve original evidence ID, immutable receipt digest and original episode kind.
                eid=k.evidence(c,'daily-event-ledger',raw['id'],receipt,end,meta,row['ingested']);kind,source,subject=raw['kind'],raw['source'],raw['subject'] or '';desc=str(receipt.get('description',''))[:300]
            elif row['source']=='home-occupancy':
                ev=body.get('evidence') or {};meta={q:ev[q] for q in HOME_KEYS if q in ev};meta.update(normalized)
                eid=k.evidence(c,'living-event-ledger',row['id'],body,end,meta,row['ingested']);kind,source,subject=row['type'],row['source'],'';desc=f"{kind}; {row['status']}; anonymous household event or count audit, no person identity inferred"
            else:raise ValueError('unknown living event source')
            prior=c.execute('SELECT metadata FROM evidence WHERE id=?',(eid,)).fetchone()
            exists=c.execute('SELECT id FROM episode WHERE id=?',(eid,)).fetchone()
            if exists:
                # Update only this exact derived metadata; immutable source and episode remain as archived.
                before=json.loads(prior[0]);merged={**before,**meta}
                if merged!=before:
                    c.execute('UPDATE evidence SET metadata=? WHERE id=?',(k.enc(merged),eid));refreshed+=1
                    c.execute("DELETE FROM kb_fts WHERE category='episode' AND ref=?",(eid,))
                    c.execute('INSERT INTO kb_fts VALUES(?,?,?)',(eid,'episode',' '.join([kind,source,subject,desc,k.enc(merged)])))
            else:
                c.execute('INSERT INTO episode VALUES(?,?,?,?,?,?,?)',(eid,subject,kind,source,start,end,desc));c.execute('INSERT INTO kb_fts VALUES(?,?,?)',(eid,'episode',' '.join([kind,source,subject,desc,k.enc(meta)])));added+=1
        if rows:c.execute('INSERT INTO living_event_cursor VALUES(?,?,?,?) ON CONFLICT(source) DO UPDATE SET last_rowid=excluded.last_rowid,last_event_id=excluded.last_event_id,updated_at=excluded.updated_at',(key,rows[-1]['rowid'],rows[-1]['id'],time.time()))
        c.commit()
        return {'status':'indexed','count':len(rows),'added':added,'refreshed':refreshed,'latestEpisodeEnd':c.execute('SELECT max(end) FROM episode').fetchone()[0],'cursor':rows[-1]['rowid'] if rows else cursor}
    except BaseException:c.rollback();raise
    finally:l.close();d.close();c.close()

def main():
    p=argparse.ArgumentParser();p.add_argument('--db',type=P,required=True);p.add_argument('--living',type=P,required=True);p.add_argument('--daily',type=P,required=True);p.add_argument('--drain',action='store_true');a=p.parse_args();total={'count':0,'added':0,'refreshed':0}
    for _ in range(64 if a.drain else 1):
        r=sync(a.db,a.living,a.daily)
        if r['status']!='indexed':print(k.enc(r));return
        for q in total:total[q]+=r[q]
        if r['count']<512:break
    print(k.enc({**r,**total}))
if __name__=='__main__':main()
