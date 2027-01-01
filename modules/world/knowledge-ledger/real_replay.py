"""Real chronological audit using existing event receipts only; no synthetic labels."""
import knowledge_ledger as k
import collections,json,time,sqlite3,pathlib,statistics
D=k.STAGE
source=k.ROOT/'state/daily-event-ledger.sqlite'
with k.ro(source) as src:
    src.execute('BEGIN')
    real=list(src.execute('SELECT id,kind,source,subject,start,end,body FROM events ORDER BY end,id'))
    cut=real[int(len(real)*.8)]['end']
    until=max(x['end'] for x in real)
    start=min(x['start'] for x in real)
    train=[x for x in real if x['end']<=cut]
    hold=[x for x in real if x['end']>cut]
    print('Actual chronological split:',len(train),len(hold),k.iso(cut))
    assert train and hold
    dbpath=D/('replay-'+str(time.time_ns())+'.sqlite')
    c=k.init(dbpath)
    t=time.perf_counter()
    with c:
        n=k.events_import(c,source,until=cut); k.relink(c)
    assert n>=len(train)
    before_count=c.execute('SELECT COUNT(*) FROM episode').fetchone()[0]
    # Capture references by source IDs and compare exact prior source snapshot.
    assert set(x['id'] for x in train)<=set(x[0] for x in c.execute("SELECT source_id FROM evidence WHERE source_kind='daily-event-ledger'"))
    before=k.counts(c,start,cut)
    actual=dict(collections.Counter(x['kind'] for x in train if x['start']>=start))
    # Ingestion may read concurrently appended late events; require exact count for audited source snapshot.
    assert before==actual,(before,actual)
    with c:
        k.events_import(c,source,until=until,after=cut);k.relink(c)
    after=k.counts(c,start,cut)
    assert before==after
    assert k.counts(c,start,until)==dict(collections.Counter(x['kind'] for x in real if x['start']>=start))
    checks=[]
    # On real versioned track receipts, compare current-at-time against raw event SQL.
    raw_versions=collections.defaultdict(list)
    for r in real:
        if r['kind']!='coverage-region-changed':continue
        x=json.loads(r['body']).get('evidence') or {}
        if x.get('toZoneId') and x.get('trackerRunId') and x.get('trackId') and x.get('graphVersion') and x.get('sourceObservationIds'):
            entity='track:'+k.digest([x['trackerRunId'],x['trackId']])
            raw_versions[(entity,x['graphVersion'])].append((r['end'],x['toZoneId'],r['id']))
    for (entity,scope), versions in raw_versions.items():
        if len(versions)<2:continue
        for receipt in versions:
            if receipt[0]<=cut:continue
            t0=receipt[0]-.000001
            prior=[v for v in versions if v[0]<=t0]
            if not prior:continue
            latest=max(v[0] for v in prior); expected={v[1] for v in prior if v[0]==latest}
            found=[x for x in k.current(c,entity,t0) if x['scope']==scope and x['semantics']=='last-observed-state' and not x['valid_to']]
            assert {x['value'] for x in found}==expected
            assert all(x['currentWorldPresence']=='unknown' and x['valid_from']<=t0 for x in found)
            checks.append({'entity':entity,'scope':scope,'queryAsOf':k.iso(t0),'expected':len(expected),'receiptId':receipt[2]})
    n0=c.execute("SELECT count(*) FROM evidence").fetchone()[0]
    nrel=c.execute("SELECT count(*) FROM relation").fetchone()[0]
    with c:
        k.events_import(c,source,until=until);k.relink(c)
    assert c.execute("SELECT count(*) FROM evidence").fetchone()[0]==n0
    assert c.execute("SELECT count(*) FROM relation").fetchone()[0]==nrel
    c.close()
    result={'sourceEvents':len(real),'train':len(train),'holdout':len(hold),'cutoff':k.iso(cut),'countKindsExact':len(actual),'historicalStateTestsExact':len(checks),'noFutureStateLeakage':True,'duplicateImportStable':True,'seconds':time.perf_counter()-t,'modelCalls':0,'benchmarkMeaning':'Correct retrieval versus the existing actual event ledger, not physical ground truth.'}
kb=k.ro(D/'knowledge-v2.sqlite')
r=k.search(kb,'red bowl')
assert r and all('assertion' in x for x in r[:2])
b=[x['assertion'] for x in r if x.get('assertion',{}).get('label')=='red bowl']
assert any(x['status']=='supported' and x['semantics']=='historical-image-region' for x in b)
assert any(x['status']=='proposed' for x in b)
assert all(x['currentWorldPresence']=='unknown' for x in b)
d=k.search(kb,'countertop')
assert any(x.get('assertion',{}).get('status')=='proposed' for x in d)
assert kb.execute('SELECT COUNT(*) FROM core').fetchone()[0]==2
pages=k.wiki(kb,D/'wiki',k.iso(time.time()))
result.update(wikiPages=pages,redBowlGroundedAndUnresolvedSeparate=True,typedDecisionNotPromoted=True,coreBlocks=2,dbBytes=(D/'knowledge-v2.sqlite').stat().st_size)
(D/'real-replay-results.json').write_text(json.dumps(result,indent=2),encoding='utf8')
print(json.dumps(result,indent=2))

