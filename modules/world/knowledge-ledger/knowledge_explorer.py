"""Read-only visual search over the actual Housebot KB; no model or new store."""
import argparse,json,pathlib,re,time,sys
import knowledge_ledger as k
def present(c,a):
    return {'id':a['id'],'entityId':a['entity_id'],'label':a['label'],'predicate':a['predicate'],'scope':a['scope'],'status':a['revisionState'],'semantics':a['semantics'],'observedAt':k.iso(a['valid_from']),'recordedAt':k.iso(a['recorded_at']),'validUntil':k.iso(a['valid_to']) if a['valid_to'] else None,'value':a['value'],'currentPresence':a['currentWorldPresence'],'evidence':[{**x,'observedAt':k.iso(x['observed_at']),'recordedAt':k.iso(x['recorded_at'])} for x in a['evidence']]}
def entity_info(c,id):
    x=c.execute('SELECT * FROM entity WHERE id=?',(id,)).fetchone()
    if not x:raise ValueError('unknown entity')
    return dict(x)
def graph(c,assertions,episodes):
    nodes={};edges=[]
    def add(id,label,kind,**extra):nodes[id]={'id':id,'label':label,'kind':kind,**extra}
    for a in assertions:
        ent=entity_info(c,a['entityId']); eid='entity:'+ent['id']; aid='assertion:'+a['id']
        add(eid,ent['label'],'entity',ref=ent['id'],entityKind=ent['kind'])
        add(aid,a['predicate'].replace('-',' '),'assertion',ref=a['id'],entityId=ent['id'],status=a['status'],observedAt=a['observedAt'])
        edges.append({'from':eid,'to':aid,'kind':'has-assertion'})
    for e in episodes:
        eid='event:'+e['id']
        add(eid,e['kind'].replace('-',' '),'episode',ref=e['id'],source=e['source'],observedAt=e['observedAt'])
    ids=[a['id'] for a in assertions]
    if ids:
        marks=','.join('?' for _ in ids)
        for r in c.execute('SELECT * FROM relation WHERE source_id IN ('+marks+') AND target_id IN ('+marks+')',ids+ids):
            edges.append({'from':'assertion:'+r['source_id'],'to':'assertion:'+r['target_id'],'kind':r['kind']})
    return {'nodes':list(nodes.values()),'edges':edges}
def episode(c,id):
    r=c.execute('SELECT ep.*,e.source_kind,e.source_id,e.receipt_sha,e.observed_at,e.recorded_at,e.metadata FROM episode ep JOIN evidence e ON ep.id=e.id WHERE ep.id=?',(id,)).fetchone()
    if not r:raise ValueError('unknown event')
    return {'id':r['id'],'kind':r['kind'],'subject':r['subject'],'source':r['source'],'observedAt':k.iso(r['end']),'startAt':k.iso(r['start']),'description':r['description'],'sourceKind':r['source_kind'],'sourceId':r['source_id'],'receiptSha256':r['receipt_sha'],'recordedAt':k.iso(r['recorded_at']),'evidence':json.loads(r['metadata']),'currentPresence':'unknown'}
def explore(db,args):
    if not isinstance(args,dict) or set(args)-{'kind','query','id','asof','limit'}:raise ValueError('unknown arguments')
    kind=args.get('kind','overview');limit=args.get('limit',12)
    if type(limit)!=int or not 1<=limit<=24:raise ValueError('limit')
    asof=k.stamp(args['asof']) if args.get('asof') else time.time()
    c=k.ro(db)
    try:
        newest=c.execute('select max(recorded_at) from evidence').fetchone()[0]
        base={'status':'ok','kind':kind,'asof':k.iso(asof),'ledgerNewestRecordedAt':k.iso(newest) if newest else None,'currentStateNote':'Historical evidence and unresolved hypotheses, not current presence. Use live sensing for current state.'}
        if kind in ('overview','search'):
            assertions=[];episodes=[]
            if kind=='overview':
                q=c.execute("""SELECT a.id,a.entity_id FROM assertion a JOIN entity e ON a.entity_id=e.id
                    WHERE a.status='supported' AND e.kind IN ('mapped-candidate','source-local-region-hypothesis') AND a.valid_from<=?
                    ORDER BY CASE e.kind WHEN 'mapped-candidate' THEN 0 ELSE 1 END,e.label,a.valid_from DESC LIMIT ?""",(asof,limit))
                for a in q:
                    found=next((x for x in k.current(c,a['entity_id'],asof) if x['id']==a['id']),None)
                    if found:assertions.append(present(c,found))
            else:
                q=args.get('query','')
                if not isinstance(q,str) or not 1<=len(q.strip())<=200:raise ValueError('query')
                for x in k.search(c,q,limit=limit,asof=asof):
                    if x['category']=='assertion':assertions.append(present(c,x['assertion']))
                    elif x['category']=='episode':episodes.append(episode(c,x['ref']))
            base.update(graph=graph(c,assertions,episodes),assertions=assertions,episodes=episodes)
            if kind=='overview':
                base['counts']={'entities':c.execute('SELECT COUNT(*) FROM entity').fetchone()[0],'assertions':c.execute('SELECT COUNT(*) FROM assertion').fetchone()[0],'evidence':c.execute('SELECT COUNT(*) FROM evidence').fetchone()[0],'episodes':c.execute('SELECT COUNT(*) FROM episode').fetchone()[0],'revisionLinks':c.execute('SELECT COUNT(*) FROM relation').fetchone()[0]}
                base['core']=[{'key':r['key'],'value':json.loads(r['value']),'source':json.loads(r['source']),'updatedAt':k.iso(r['updated_at'])} for r in c.execute('SELECT * FROM core ORDER BY key')]
        elif kind=='entity':
            id=args['id'];e=entity_info(c,id)
            rows=[present(c,a) for a in k.current(c,id,asof)[:limit]]
            base.update(entity=e,assertions=rows,graph=graph(c,rows,[]))
        elif kind=='assertion':
            id=args['id'];e=c.execute('SELECT entity_id FROM assertion WHERE id=?',(id,)).fetchone()
            if not e:raise ValueError('unknown assertion')
            a=next((x for x in k.current(c,e[0],asof) if x['id']==id),None)
            if not a:raise ValueError('outside selected time')
            detail=present(c,a)
            for ev in detail['evidence']:
                meta=c.execute('SELECT metadata FROM evidence WHERE id=?',(ev['id'],)).fetchone()
                ev['metadata']=json.loads(meta[0]) if meta else None
            base.update(assertion=detail,entity=entity_info(c,e[0]))
        elif kind=='episode':base.update(episode=episode(c,args['id']))
        else:raise ValueError('kind')
        return base
    finally:c.close()
def main():
    p=argparse.ArgumentParser();p.add_argument('--db',required=True,type=pathlib.Path);p.add_argument('--args',required=True);a=p.parse_args()
    try:print(k.enc(explore(a.db,json.loads(a.args))))
    except Exception as e:print(k.enc({'status':'error','error':type(e).__name__}));sys.exit(1)
if __name__=='__main__':main()

