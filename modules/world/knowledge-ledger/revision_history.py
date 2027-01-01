"""Read-only actual source-ingestion-time historical revisions.
No occupancy reconstruction; current estimate remains sense_world/home authority."""
import argparse,json,pathlib,time
import knowledge_ledger as k
def revisions(path,asof,knownat):
    observed=k.stamp(asof);known=k.stamp(knownat)
    c=k.ro(path)
    try:
        out=[]
        for x in c.execute("""SELECT id,type,status,start,end,sourceid,ingested,body FROM events
             WHERE source='home-occupancy' AND type IN ('home.count.corrected','home.estimate.revised') 
             AND end<=? AND ingested<=? ORDER BY ingested,id""",(observed,known)):
            r=json.loads(x['body']);e=r['evidence']
            out.append({'id':x['id'],'sourceId':x['sourceid'],'type':x['type'],'status':x['status'],'observedAt':k.iso(x['end']),'sourceRecordedAt':k.iso(x['ingested']),
                'receiptSha256':k.digest(r),'revision':{a:e[a] for a in ('expectedCount','previousExpectedCount','basis','kind','fromCount','toCount','sourceObservationIds','reviewInterval','crossingCounts','baselineCorrectionId','reason') if a in e},
                'currentOccupancy':'not inferred'})
        return {'status':'ok','asOf':asof,'knownAt':knownat,'revisions':out,'note':'Actual archived source revisions only. Before source ingestion a correction is unknown. Prior value stated by a later correction is not retroactively asserted as an earlier independently verified fact. No occupancy recomputation or current count.'}
    finally:c.close()
def main():
    p=argparse.ArgumentParser();p.add_argument('--db',type=pathlib.Path,default=k.ROOT/'state/living-events.sqlite')
    p.add_argument('--asof',required=True);p.add_argument('--known-at',required=True)
    a=p.parse_args(); print(k.enc(revisions(a.db,a.asof,a.known_at)))
if __name__=='__main__':main()

