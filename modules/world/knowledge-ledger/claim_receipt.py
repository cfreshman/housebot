"""One committed assertion and its cited evidence. No model or sensor calls."""
import time
import knowledge_ledger as k


def check_commit(path,args,result,actor):
    # A failure after commit must never turn into an instruction to retry a
    # possibly successful operation. Preserve the ID and report the check.
    ref=result['assertionId']
    detail={'kind':'assertion','assertionId':ref}
    c=None
    try:
        c=k.ro(path)
        c.execute('BEGIN')
        row=c.execute("""SELECT a.*,s.writer_key FROM assertion a
            LEFT JOIN proposal_submission s ON s.assertion_id=a.id AND s.writer_key=?
            WHERE a.id=?""",(k.digest(actor),ref)).fetchone()
        if not row:
            return {'status':'missing','read':detail}
        expected=result['relation'] if 'relationTarget' in args else args['value']
        links={r[0] for r in c.execute('SELECT evidence_id FROM assertion_evidence WHERE assertion_id=?',(ref,))}
        ok=(row['entity_id']==args['entity'] and row['predicate']==args['predicate']
            and row['scope']==args['scope'] and row['value_json']==k.enc(expected)
            and row['writer_key']==k.digest(actor) and links==set(args['evidenceIds']))
        if 'correction' in result:
            edge=c.execute('SELECT replacement_id FROM claim_correction WHERE prior_id=?',
                           (result['correction']['correctsAssertionId'],)).fetchone()
            ok=ok and edge is not None and edge[0]==ref
        artifact_check={}
        if 'artifactLinks' in args:
            from claim_artifacts import matches
            linked=matches(c,ref,args['artifactLinks'])
            ok=ok and linked
            artifact_check={'artifactLinkCount':len(args['artifactLinks']),
                            'artifactLinksMatched':linked}
        return {'status':'matched' if ok else 'mismatch','recordedAt':k.iso(row['recorded_at']),
                **artifact_check,
                'observedThrough':k.iso(row['valid_from']),'citationCount':len(links),'read':detail,
                'scope':('Stored claim, writer, citations and exact artifact associations. No physical verification.'
                         if artifact_check else 'Stored subject, property, scope, value, writer and citation links only. No physical verification.')}
    except Exception:
        return {'status':'unavailable','read':detail}
    finally:
        if c is not None:
            c.close()


def read(c,args,asof):
    from entity_read import evidence_windows,project_search
    from knowledge_relations import ts
    at=ts(asof)
    known=ts(args['knownAt']) if args.get('knownAt') else time.time()
    ref=args['assertionId']
    out={'status':'ok','kind':'assertion','asof':k.iso(at),'knownAt':k.iso(known),
         'assertionId':ref,'recordState':'not-found-at-cutoff','result':[]}
    row=c.execute('SELECT entity_id FROM assertion WHERE id=? AND valid_from<=? AND recorded_at<=?',
                  (ref,at,known)).fetchone()
    if not row:
        return out
    a=next((a for a in k.current(c,row['entity_id'],at,known,include_corrected=True) if a['id']==ref),None)
    if a is None:
        return out
    if a['semantics']=='named-spatial-pin':
        project_search(c,[{'assertion':a}],at,known)
    evidence_windows(c,[a],asof=out['asof'],known_at=out['knownAt'])
    out.update(recordState=a['revisionState'] if a.get('correction') else 'recorded',result=[a],
               note='Exact archived record. Recorded does not mean verified, latest or still present.')
    return out
