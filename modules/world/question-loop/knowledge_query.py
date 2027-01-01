"""Read-only paging of the original local decision receipts."""
import argparse,json,sqlite3,datetime,sys,re
from pathlib import Path
from question_evidence import canonical


def _positive_id(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-f0-9]{64}',value):
        raise ValueError('decision evidence id')
    return value


def _utc(value):
    d=datetime.datetime.fromisoformat(value.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('timezone')
    return d.astimezone(datetime.timezone.utc).isoformat()


def resolve_measurements(state,allowed,term,*,group=False):
    """Follow issued request and artifact identities, never time/name similarity."""
    if state is None or not isinstance(allowed,list) or not allowed:return None
    import sensory_workspace as workspace
    with workspace.connection(state) as c:
        c.execute("begin")
        selector='senseRequestId'
        if c.execute("SELECT 1 FROM requests WHERE id=?",(term,)).fetchone():
            request=workspace._request(c,term,allowed)
            keys=request.get('artifactIds') or []
        elif not group:
            item=workspace._artifact(c,term,allowed)
            request=workspace._request(c,item['senseRequestId'],allowed)
            if item['artifactId'] not in request['artifactIds']:return None
            keys=[item['artifactId']];selector='artifactId'
        else:return None
        if request.get('kind')!='ask_decision':return None
        ids=[];sources=set(request['sources'])
        for key in keys:
            item=workspace._artifact(c,key,allowed)
            if item.get('senseRequestId')!=request['senseRequestId'] or item['artifactId']!=key:return None
            sources.update(item['sources'])
            if item.get('kind') not in ('choice','box','noul','score','temporal_grounding'):continue
            measured=workspace.recorded_answer(item)
            ids.append(_positive_id(measured.get('decisionEvidenceId')))
        if not ids or not sources.issubset(allowed):return None
        return list(dict.fromkeys(ids)),dict(matchedBy=selector,senseRequestId=request['senseRequestId'],
            sources=sorted(sources),measurementCount=len(set(ids)),
            meaning='The supplied ID resolves to these historical decision receipts. No new image or judgment was requested.')


def subject_index(db,filters,values,args,allowed,watermark,limit):
    """Offer exact lookup spellings only after an empty literal subject read.
    Keep time, camera, attribute and snapshot constraints on every candidate.
    The hints never populate observations or identify a catalog subject.
    """
    import unicodedata
    def words(v):return set(re.findall(r'[^\W_]+',unicodedata.normalize('NFKC',v).casefold()))
    terms=words(args['subject'])
    if not terms or not allowed or not watermark:return
    if filters[:1]!=['subject = ? COLLATE NOCASE']:return
    where=' AND '.join(filters[1:])
    broad={k:v for k,v in args.items() if k not in ('subject','offset')}
    broad.update(kind='decision',decisionThroughId=watermark)
    # Candidates outside the grant cannot affect names, scores or counts.
    # Group by the original wording. Keep only public target names and IDs.
    db.create_function('target_overlap',1,lambda x:len(words(x)&terms) if isinstance(x,str) else 0)
    data={}
    candidates=db.execute('SELECT id,subject,observed_at,receipt FROM decision_evidence WHERE '+
        where+' AND target_overlap(subject)>0 ORDER BY observed_at DESC,rowid ASC',values[1:])
    grant=set(allowed)
    for eid,subject,observed,encoded in candidates:
        if subject in data:continue
        measurement=json.loads(encoded)
        f=measurement.get('frame') or {}
        required=set(f.get('sources') or [])
        for view in f.get('views') or [f]:
            if view.get('source'):required.add(view['source'])
            required.update((view.get('referenceBinding')or{}).get('sources') or [])
        for other in ('audioCoverage','referenceInputs'):
            v=f.get(other)or{}
            if v.get('source'):required.add(v['source'])
            required.update(v.get('sources')or[])
        if not required or not required<=grant or (measurement.get('question')or{}).get('subject')!=subject:continue
        w=words(subject)
        data[subject]=(len(w&terms)/len(w|terms),sorted(required),dict(subject=subject,evidenceId=eid,observedAt=observed))
    ranked=sorted(data.values(),key=lambda z:-z[0])[:limit]
    sources=sorted({s for _,needed,_ in ranked for s in needed})
    return dict(sources=sources,similarTargetCount=len(data),targetWording=[v for _,_,v in ranked],
          browse=broad,meaning='No literal subject match in this selection. These are prior question wordings with shared words, not the answer to your question. Use an evidenceId for a particular measurement, or add an exact subject to browse. Without a subject, browse and nextPage cover all remaining filters.')


def query(path,args,*,state=None,allowed=None):
    if set(args)-{'subject','attribute','since','until','limit','evidenceId','afterEvidenceId','decisionThroughId','source','offset','senseRequestId','targetSource'}:
        raise ValueError('unsupported arguments')
    filters=[];values=[]
    for k in ('subject','attribute'):
        if k in args:
            v=args[k]
            if not isinstance(v,str) or not 1<=len(v)<=400:raise ValueError(k)
            filters.append(k+' = ? COLLATE NOCASE');values.append(v)
    if 'source' in args:
        source=args['source']
        if not isinstance(source,str) or not source.strip():raise ValueError('source')
        # Only actual selected inputs count. The request envelope may have a
        # synthetic source name and an indexed Box sees just its selected still.
        filters.append("""(
          (coalesce(json_array_length(receipt,'$.frame.views'),0)=0 AND
            json_extract(receipt,'$.frame.source')=?)
          OR json_extract(receipt,'$.frame.audioCoverage.source')=?
          OR EXISTS(SELECT 1 FROM json_each(receipt,'$.frame.views') v
                    WHERE json_extract(v.value,'$.source')=?)
        )""")
        values.extend([source,source,source])
    offset=args.get('offset',0)
    if type(offset)is not int or offset<0:raise ValueError('offset')
    # The native receipt writer stores UTC. Bound on the original observed time,
    # not the later arrival of the model answer.
    lo=_utc(args['since']) if 'since' in args else None
    hi=_utc(args['until']) if 'until' in args else None
    if lo and hi and hi<lo:raise ValueError('since after until')
    if lo:filters.append('observed_at >= ?');values.append(lo)
    if hi:filters.append('observed_at <= ?');values.append(hi)
    if 'evidenceId' in args and 'senseRequestId' in args:raise ValueError('one selector')
    key='senseRequestId' if 'senseRequestId'in args else 'evidenceId'
    term=_positive_id(args[key]) if key in args else None
    summary=None
    limit=args.get('limit',12)
    if type(limit)!=int or not 1<=limit<=50:raise ValueError('limit')
    if not Path(path).is_file():
        return {'status':'unavailable','observations':[],'note':'No configured evidence ledger yet. No conclusion about observations.'}
    db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)
    try:
        db.execute('pragma query_only=on')
        db.execute('begin')
        if term:
            if key=='evidenceId' and db.execute('SELECT 1 FROM decision_evidence WHERE id=?',(term,)).fetchone():
                filters.append('id=?');values.append(term)
            else:
                try:binding=resolve_measurements(state,allowed,term,group=key=='senseRequestId')
                except (ValueError,KeyError,OSError,sqlite3.Error,ImportError,TypeError):binding=None
                if not binding:
                    return dict(status='ok',observations=[],hasMore=False,nextPage=None,
                         note='No accessible decision receipt for this ID. For another kind of observation use sense_reference with its original selector.')
                selected,summary=binding
                filters.append('id in (select value from json_each(?))');values.append(json.dumps(selected))
        if 'targetSource' in args:
            from decision_views import selected_view
            wanted=args['targetSource']
            if not isinstance(wanted,str) or not wanted or not allowed or wanted not in allowed:
                raise ValueError('target source unavailable')
            grants=set(allowed)
            def selected(raw):
                # A source can have been shown to the judge even though a
                # question targets another image. Use the native image binding.
                try:
                    record=json.loads(raw)
                    frame=record['frame']
                    if frame.get('audioCoverage') or frame.get('videoCoverage') or frame.get('requestedRange'):
                        return 0
                    inputs=frame.get('views') or [frame]
                    required={v['source'] for v in inputs}
                    required.update(frame.get('sources')or[])
                    for v in inputs:
                        required.update((v.get('referenceBinding')or{}).get('sources')or[])
                    if wanted not in required or not required<=grants:return 0
                    target=selected_view(record,None)
                    return int(bool(target and target.get('source')==wanted))
                except (ValueError,KeyError,TypeError,AttributeError,IndexError):return 0
            db.create_function('target_selected',1,selected)
            filters.append('target_selected(receipt)=1')
        # A slow model can file an older observation after this page was read.
        # Freeze the last committed native row, retaining its immutable ID.
        if 'decisionThroughId' in args:
            high=db.execute('select rowid,id from decision_evidence where id=?',
                            (_positive_id(args['decisionThroughId']),)).fetchone()
            if high is None:raise ValueError('decision snapshot unavailable')
        else:
            high=db.execute('select rowid,id from decision_evidence order by rowid desc limit 1').fetchone()
        filters.append('rowid<=?');values.append(high[0] if high else 0)
        if 'afterEvidenceId' in args:
            anchor=db.execute('select observed_at,rowid from decision_evidence where '
                              +' AND '.join(filters)+' AND id=?',
                              (*values,_positive_id(args['afterEvidenceId']))).fetchone()
            if not anchor:raise ValueError('decision outside requested snapshot')
            filters.append('(observed_at<? OR (observed_at=? AND rowid>?))')
            values.extend([anchor[0],anchor[0],anchor[1]])
        rows=db.execute('SELECT id,receipt FROM decision_evidence WHERE '+' AND '.join(filters)
                        +' ORDER BY observed_at DESC,rowid ASC LIMIT ? OFFSET ?',(*values,limit+1,offset)).fetchall()
        if not rows and not offset and not term and 'afterEvidenceId' not in args and args.get('subject') and high:
            try:
                summary=subject_index(db,filters,values,args,allowed,high[1],limit)
            except (ValueError,TypeError,KeyError,AttributeError,sqlite3.Error):
                # An ancillary hint cannot turn a valid exact result into an error.
                summary=None
    finally:
        db.close()
    page=[(eid,json.loads(raw)) for eid,raw in rows[:limit]]
    observations=[{'id':eid,**rec} for eid,rec in page]
    if 'targetSource'in args and page:
        names=set((summary or {}).get('sources',[]))
        for _,record in page:
            frame=record['frame']
            names.update(frame.get('sources')or[])
            for view in frame.get('views')or[frame]:
                names.add(view['source'])
                names.update((view.get('referenceBinding')or{}).get('sources')or[])
        summary={**(summary or {}),'sources':sorted(names),'targetSource':args['targetSource'],
            'targetMeaning':'Questions targeting a specific still from this camera. Other views may have provided context.'}
    from box_layout import layout
    from timing_support import for_page
    from visual_lineage import visual_lineage
    nxt=None
    if len(rows)>limit:
        nxt={**args,'kind':'decision','limit':limit,'decisionThroughId':high[1],
             'afterEvidenceId':rows[limit-1][0]}
        nxt.pop('offset',None)
    parents=visual_lineage((rec for _,rec in page),collection='observations')
    if state and allowed and page:
        try:
            from instance_options import from_page
            options=from_page(state,allowed,page)
            if options:
                # Recheck the full source grant at delivery, even for a
                # selected still taken from a larger group.
                required={x['source'] for x in options['selections']}
                for _,record in page:
                    frame=record.get('frame') or {}
                    required.update(x['source'] for x in frame.get('views',[]) if x.get('source'))
                if required.issubset(allowed):
                    summary=dict(summary or {})
                    summary.update(sources=sorted(set(summary.get('sources',[]))|required),instanceOptions=options)
        except (OSError,ImportError,ValueError,KeyError,TypeError,IndexError,sqlite3.Error):
            pass
    return {**({'judgmentSummary':summary} if summary else {}),**parents,**layout(page,page=True),**for_page(page),'status':'ok','observations':observations,'hasMore':nxt is not None,'nextPage':nxt,
            'note':'Historical model judgments. Use nextPage unchanged for older observations from this snapshot.'}

def main():
    p=argparse.ArgumentParser();p.add_argument('--db',type=Path,required=True);p.add_argument('--args',required=True);p.add_argument('--state',type=Path);p.add_argument('--allowed-sources');a=p.parse_args()
    try:print(canonical(query(a.db,json.loads(a.args),state=a.state,allowed=json.loads(a.allowed_sources) if a.allowed_sources else None)))
    except Exception as e:print(canonical({'status':'error','error':type(e).__name__,'note':'Knowledge ledger unavailable or invalid.'}));sys.exit(1)
if __name__=='__main__':main()
