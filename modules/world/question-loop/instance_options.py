"""Recover one exact still per ambiguous group. No image, inference or write."""
from pathlib import Path
import json,sqlite3
from contextlib import closing
from question_evidence import canonical,digest

def is_multiple(record):
    a=record.get('answer') or {}
    q=record.get('question') or {}
    return (a.get('type')=='choice' and a.get('value')=='multiple' and
        q.get('attribute')=='Recognition and visible support' and
        set(q.get('criteria') or {})=={'standing','visible','partial','multiple','uncertain','unseen'})

def match(key,record,choice,images):
    if not is_multiple(record) or digest(canonical({k:v for k,v in record.items() if k!='receivedAt'}).encode())!=key:return
    if choice.get('kind')!='choice' or choice['payload'].get('decisionEvidenceId')!=key:return
    if choice['payload'].get('answer')!=record['answer']:return
    frame=record['frame']
    if frame.get('videoCoverage') or frame.get('audioCoverage'):return
    views=frame.get('views') or [frame]
    index=record['question'].get('imageIndex',0 if len(views)==1 else None)
    if type(index)is not int or not 0<=index<len(views):return
    v=views[index]
    if v.get('annotated') or v.get('derived') or (v.get('derivation')or{}).get('format') in ('overlay','map'):return
    hits=[im for im in images if im['kind']=='image' and im['senseRequestId']==choice['senseRequestId']
            and im['slot']==index and im['artifactId'] in choice.get('derivedFrom',[])
            and im['source']==v['source'] and im['observedAt']==v['observedAt']
            and im['payload']['view']['sha256']==v['sha256']]
    if len(hits)!=1:return
    return (hits[0],dict(issuedDecision=key,subject=record['question']['subject']))

def group(matches):
    grouped={}
    for item in matches:
        if not item:continue
        image,target=item
        aid=image['artifactId']
        row=grouped.setdefault(aid,dict(source=image['source'],observedAt=image['observedAt'],
            check=dict(tool='sense_segment',args=dict(artifactId=aid,method='instances')),targets=[]))
        if target not in row['targets']:row['targets'].append(target)
    if grouped:
        return dict(selections=list(grouped.values()),
            meaning='Several matches were reported. One forced box may cover only one of them. Each optional check uses one original image, if still available, for all targets on that image. Detector labels and masks are proposals. Check individual subjects and avoid counting across views.')

def from_page(state,allowed,page):
    if not state or not allowed or not any(is_multiple(rec) for _,rec in page):return
    import sensory_workspace as ws
    matches=[]
    with ws.connection(state) as c:
        c.execute('begin')
        for native,record in page:
            if not is_multiple(record):continue
            choice=ws._artifact(c,native,allowed)
            req=ws._request(c,choice['senseRequestId'],allowed)
            if req['kind']!='ask_decision' or choice['artifactId'] not in req['artifactIds']:continue
            images=[ws._artifact(c,i,allowed) for i in choice['derivedFrom'] if i in req['artifactIds']]
            matches.append(match(native,record,choice,images))
    return group(matches)

def from_group(records,config):
    choices=[x for x in records if x['kind']=='choice' and (x['payload'].get('answer') or {}).get('value')=='multiple']
    if not choices:return
    path=Path(config()['evidenceDb'])
    matches=[]
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.15)) as c:
        c.execute('pragma query_only=on')
        for choice in choices:
            key=choice['payload'].get('decisionEvidenceId')
            row=c.execute('select receipt from decision_evidence where id=?',(key,)).fetchone()
            if row:matches.append(match(key,json.loads(row[0]),choice,records))
    return group(matches)
