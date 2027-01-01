"""Read-only structured queries shared by the local agent and scheduled explorers."""
import argparse,json,sys,pathlib,time,sqlite3
import knowledge_ledger as k
def unresolved(c, ident, args, asof, limit, field='entity', ambiguous=False):
    """A name search can yield useful observations without resolving identity."""
    from entity_read import entity_overview
    from related_entities import candidates
    fallback={key:args[key] for key in ('asof','knownAt') if args.get(key)}
    fallback.update(kind='entities',query=ident.strip()[:120],limit=limit)
    page=entity_overview(c,fallback,limit,asof) if ident.strip() else {'result':[],'knownAt':args.get('knownAt')or k.iso(time.time())}
    known=page.get('knownAt')or args.get('knownAt')or k.iso(time.time())
    if not args.get('asof')and not args.get('knownAt')and not c.execute(
            "SELECT 1 FROM entity WHERE kind IN ('physical-entity','spatial-pin','nonphysical-entity') LIMIT 1").fetchone():
        return {'status':'ok','kind':args['kind'],'resolved':False,'entity':None,'result':[],
                'asof':asof,'knownAt':known,'resolution':'unresolved','catalogEmpty':True,
                'unresolvedField':field,'candidates':[],
                'note':'No current named entities. Old IDs do not refer to active records. Use available observations to establish subjects by name. For a new physical location, pin_spatial_thing accepts a new name and the selected measurement.'}
    names=[]
    for item in page['result']:
        name={key:item[key] for key in ('entityId','entityType','name')}
        fact=item.get('latestFact')
        if fact:
            name['latestStoredObservation']={key:fact.get(key) for key in
                ('predicate','summary','evidenceObservedAt','evidenceIds','time')}
        names.append(name)
    if not names and ident.strip():
        names=candidates(c,query=ident,at=k.stamp(asof),known=k.stamp(page['knownAt']),
                         historical=bool(args.get('asof') or args.get('knownAt')),limit=min(limit,3))
        fallback.update(kind='related')
    return {'status':'ok','kind':args['kind'],'resolved':False,'entity':None,'result':[],
            'asof':asof,'knownAt':known,'resolution':'ambiguous' if ambiguous else 'unresolved','unresolvedField':field,
            'candidates':names,'next':{'tool':'get_knowledge','arguments':fallback},
            'note':'No single named subject resolved. Related records are historical. Select a matching entityId or explicitly give a new name and type in propose_knowledge. Looking up a name creates nothing.'}

def _read(path,args):
    if set(args)-{'kind','query','entity','since','until','asof','knownAt','limit','relationTarget','predicate','direction','offset','entityType','evidenceId','source','includeCorrected','uncitedOnly','placement','afterEvidenceId','forecastId','assertionId'}:raise ValueError('unsupported parameter')
    if not path.exists():return {'status':'unavailable','note':'No derived ledger; not evidence of absence'}
    limit=args.get('limit',8)
    if type(limit)!=int or not 1<=limit<=50:raise ValueError('limit')
    kind=args.get('kind','search')
    asof=args.get('asof') or k.iso(time.time())
    c=k.ro(path)
    try:
        # All parts of one answer see the same set of committed records.
        c.execute('BEGIN')
        if kind=='questions':
            from open_questions import page as question_page
            return question_page(c,args,asof,limit)
        if kind=='index':
            from knowledge_index import page as index_page
            return index_page(c,args,asof,limit)
        if kind=='recordings':
            from recording_context import page as recording_page
            return recording_page(c,args,asof,limit)
        if kind=='assertion':
            from claim_receipt import read as read_assertion
            return read_assertion(c,args,asof)
        if kind=='expectations':
            from expectation_read import page as expectation_page
            return expectation_page(c,args,asof,limit)
        if kind=='related':
            from related_entities import related_page
            return related_page(c,args,limit,asof)
        if kind=='scenes':
            from entity_read import scene_page
            return scene_page(c,args,limit,asof)
        if kind=='citations':
            from entity_read import citation_page
            return citation_page(c,args,limit,asof)
        if kind=='relations':
            from knowledge_relations import query_relations
            from world_entities import lookup
            args=dict(args)
            for field in ('entity','relationTarget'):
                if args.get(field):
                    matches=lookup(c,args[field]) if 0<len(args[field].strip())<=120 else []
                    if len(matches)!=1:
                        return unresolved(c,args[field],args,asof,limit,field,bool(matches))
                    args[field]=matches[0]['id']
            return query_relations(c,args,limit)
        if kind=='search':
            q=args['query']
            if not isinstance(q,str) or not 1<=len(q)<=400:raise ValueError('query')
            if any(field in args for field in ('entity','source','knownAt','since','until','offset')):
                from knowledge_history import page as history_page
                return history_page(c,args,asof,limit)
            result=k.search(c,q,limit=limit,asof=asof)
            from entity_read import project_search
            project_search(c,result,asof)
        elif kind=='entities':
            from entity_read import entity_overview
            page=entity_overview(c,args,limit,asof)
            if args.get('query') and not page['total'] and not args.get('placement'):
                from related_entities import candidates
                page['related']=candidates(c,query=args['query'],kind=args.get('entityType'),
                    at=k.stamp(asof),known=k.stamp(page['knownAt']),limit=min(limit,3),
                    historical=bool(args.get('asof') or args.get('knownAt')))
                page['relatedNote']='No direct name matches. These are possible leads from descriptions or shared words. Use kind related with query for more.'
            newest=c.execute('SELECT MAX(recorded_at) FROM evidence WHERE recorded_at<=?',(k.stamp(page['knownAt']),)).fetchone()[0]
            page['ledgerNewestRecordedAt']=k.iso(newest) if newest else None
            return page
        elif kind=='entity':
            from world_entities import lookup,entity_type,CANONICAL
            from entity_read import entity_links,placement_status,show_pin,evidence_windows,property_history,property_key,citations
            ident=args['entity'];row=c.execute('SELECT id,label,kind FROM entity WHERE id=?',(ident,)).fetchone()
            if row is None:
                matches=lookup(c,ident) if 0<len(ident.strip())<=120 else []
                if len(matches)!=1:
                    return unresolved(c,ident,args,asof,limit,ambiguous=bool(matches))
                row=matches[0]
                ident=row['id']
            offset=args.get('offset',0)
            if type(offset) is not int or offset<0:raise ValueError('offset')
            known=args.get('knownAt') or k.iso(time.time())
            history=k.current(c,ident,asof,known,include_corrected=args.get('includeCorrected') is True) if row else []
            history.sort(key=lambda x:(-x['valid_from'],-x['recorded_at'],x['id']))
            selected=history
            if args.get('predicate'):
                pred=property_key(args['predicate'])
                selected=[a for a in history if property_key(a['predicate'])==pred]
            result=selected[offset:offset+limit]
            if row and row['kind'] not in CANONICAL:
                end=offset+len(result)
                return {'status':'ok','kind':'entity','result':result,'resolved':False,
                        'resolution':'source-record','sourceRecordId':ident,
                        'offset':offset,'total':len(selected),'hasMore':end<len(selected),
                        'nextOffset':end if end<len(selected) else None,'asof':asof,'knownAt':known,
                        'note':'This ID groups source records. Resolve or define the named subject separately. Use evidence IDs from these records for citations and proposals.'}
            if row and row['kind'] in CANONICAL:
                links=entity_links(c,ident,{**args,'knownAt':known},limit,asof)
                from world_entities import registered_names
                registration=registered_names(c,k.stamp(asof),k.stamp(known)).get(ident)
                if history or links['links'] or registration or not (args.get('asof') or args.get('knownAt')):
                    public={'entityId':ident,'name':row['label'],'entityType':entity_type(row),
                            'hasSpatialPlacement':any(a['semantics']=='named-spatial-pin' for a in history)}
                    if registration and not history and not links['links']:
                        public['registration']=registration
                    if public['hasSpatialPlacement']:
                        public['placement'],versions=placement_status(c,ident,asof,known)
                        for a in result:
                            if a['semantics']=='named-spatial-pin':show_pin(a,versions)
                    evidence_windows(c,result,asof=asof,known_at=known)
                    from open_questions import pending,group_topics
                    open_items=pending(c,k.stamp(asof),k.stamp(known),ident)
                    refs={ev['id'] for a in result for ev in a['evidence']}
                    shared=citations(c,refs,limit,k.stamp(asof),k.stamp(known),exclude=ident)
                    from related_entities import candidates
                    nearby=candidates(c,query=None,subject=ident,at=k.stamp(asof),known=k.stamp(known),
                                      historical=bool(args.get('asof') or args.get('knownAt')),limit=min(limit,2)) if offset==0 else []
                    forecasts={}
                    if not offset and any((r.get('time') or {}).get('expectation') or
                            (r.get('time') or {}).get('expectedExpiryAt') for r in selected if 'correction' not in r):
                        from expectation_read import page as expectation_page
                        look={'kind':'expectations','entity':ident,'knownAt':known,'asof':asof}
                        if args.get('predicate'):
                            look['predicate']=args['predicate']
                        preview=expectation_page(c,look,asof,min(limit,3))
                        if preview['result']:
                            forecasts={'expectationReview':{'items':preview['result'],'note':preview['note'],'read':look}}
                    end=offset+len(result)
                    return {'status':'ok','kind':'entity','resolved':True,'entity':public,'result':result,
                            'offset':offset,'total':len(selected),'hasMore':end<len(selected),
                            'nextOffset':end if end<len(selected) else None,'asof':asof,'knownAt':known,**links,
                            'propertyHistory':property_history(history,result,c,k.stamp(asof),k.stamp(known)),**forecasts,
                            **({'openQuestions':group_topics(open_items)[:limit],'openQuestionCount':len(open_items)} if open_items else {}),
                            **({'related':nearby,'relatedNote':'Possible related labels. Check distinguishing evidence before reusing an ID. Use kind related with entityId to inspect more.'} if nearby else {}),
                            'alsoCitedBy':shared[:limit],'alsoCitedByHasMore':len(shared)>limit,
                            'citationNote':'Other named claims citing the same evidence may refer to different things. Use kind citations with evidenceId for all references.',
                            'note':'Result contains direct assertions. Links show both directions. Property history groups the page predicates across scopes for retrieval only. Recent evidence can share frames and use different criteria. Compare the meanings before comparing probabilities. Sample endpoints do not establish continuity.'}
        elif kind=='count':
            # Omitted bounds mean all available archived receipts, never live census.
            first,last,total=c.execute('SELECT MIN(start),MAX(end),COUNT(*) FROM episode').fetchone()
            lower=k.stamp(args['since']) if 'since' in args else first
            upper=k.stamp(args['until']) if 'until' in args else last
            if 'since' in args and 'until' in args and lower>upper:
                raise ValueError('since after until')
            overlap=bool(total and lower is not None and upper is not None and max(lower,first)<=min(upper,last))
            effective_lower=max(lower,first) if overlap else None
            effective_upper=min(upper,last) if overlap else None
            result=k.counts(c,effective_lower,effective_upper) if overlap else {}
            count_scope={'archiveFirstAt':k.iso(first) if first is not None else None,'archiveLastAt':k.iso(last) if last is not None else None,
                         'archiveTotalReceipts':total,'requestedSince':args.get('since'),'requestedUntil':args.get('until'),
                         'effectiveSince':k.iso(effective_lower) if overlap else None,'effectiveUntil':k.iso(effective_upper) if overlap else None,'archiveOverlap':overlap,
                         'scope':'archived receipts only; gaps and late evidence are possible'}
        elif kind=='core':
            result=[dict(x) for x in c.execute('SELECT * FROM core ORDER BY key')]
        else:raise ValueError('kind')
        newest=c.execute('SELECT MAX(recorded_at) FROM evidence').fetchone()[0]
        history={'keywordHistory':{**args,'asof':asof,'knownAt':k.iso(time.time()),'offset':0}} if kind=='search' else {}
        return {'status':'ok','kind':kind,'result':result,**history,**({'countScope':count_scope} if kind=='count' else {}),'ledgerNewestRecordedAt':k.iso(newest) if newest else None,'note':'Historical evidence and scoped hypotheses. No current-world presence from memory. Counts are archive receipt counts, not unique physical action/person counts. For current state use live sensing tools.'}
    finally:c.close()
def query(path,args):
    value=_read(path,args)
    if value.get('kind') in ('entity','assertion'):
        from claim_judgments import scheduled
        value=scheduled(path,value)
    if value.get('kind') in ('entity','assertion','questions'):
        try:
            from investigations import attach
            value=attach(path,value,args)
        except (ImportError,ValueError,KeyError,TypeError,AttributeError,OverflowError,OSError,sqlite3.Error):
            value['investigationStatus']='unavailable'
    return value

def main():
    p=argparse.ArgumentParser();p.add_argument('--db',type=pathlib.Path,required=True);p.add_argument('--args',required=True);a=p.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        print(k.enc(query(a.db,json.loads(a.args))))
    except Exception as e:
        # Diagnostic locations only. Never retain query text or exception bodies.
        import traceback
        root=pathlib.Path(__file__).resolve().parent
        frames=[f'{pathlib.Path(f.filename).stem}:{f.lineno}' for f in traceback.extract_tb(e.__traceback__)
                if pathlib.Path(f.filename).resolve().parent==root]
        print(k.enc({'status':'error','error':type(e).__name__,'locations':frames[-3:]}))
        sys.exit(1)
if __name__=='__main__':main()
