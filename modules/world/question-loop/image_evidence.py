"""Verified KB observation edges for selected images. Immutable acquisitions are untouched."""
import json,sqlite3

def target_links(views,docs):
    """A joint judgment can refer to every presented view, an indexed one only to its target."""
    targets=[[] for _ in views]
    for _,record,eid in docs:
        f=record['frame']
        shown=f.get('views') or [f]
        index=record['question'].get('imageIndex')
        if index is None or (len(views)==1 and 'presentation' in record):
            candidates=range(len(views))
        elif type(index) is int and 0<=index<len(views):
            candidates=(index,)
        else:
            raise ValueError('decision does not refer to this image selection')
        for i in candidates:
            v=views[i]
            original=shown[i] if i<len(shown) and (len(shown)==len(views)) else shown[0] if len(shown)==1 else None
            if original is None or any(original.get(k)!=v.get(k) for k in
                    ('source','observedAt','parentSha256','sha256','width','height','region')):
                raise ValueError('decision target does not match supplied exposure')
            targets[i].append(eid)
    return targets

def project(c,item):
    if item['kind']!='image':return item
    if c.execute("select 1 from sqlite_master where name='image_evidence_v1' and type='table'").fetchone():
        row=c.execute('select evidence_ids from image_evidence_v1 where artifact_id=?',(item['artifactId'],)).fetchone()
        if row is not None:return {**item,'evidenceIds':json.loads(row[0])}
    return item

def inspect(c,kb,*,apply=False):
    # Only project the affected image edges. Do not edit original request documents.
    changed=[];unresolved=[];checked=0
    if apply:
        c.execute('CREATE TABLE IF NOT EXISTS image_evidence_v1 (artifact_id TEXT PRIMARY KEY, evidence_ids TEXT NOT NULL)')
    for row in c.execute("SELECT id,doc FROM artifacts WHERE json_extract(doc,'$.kind')='image'"):
        a=json.loads(row[1])
        original=a['evidenceIds'];i=a['slot']
        if len(original)<2:continue
        refs=[];ok=True
        for ident in original:
            hit=kb.execute('select source_kind,metadata from evidence where id=?',(ident,)).fetchone()
            if not hit or hit[0]!='decision_evidence':ok=False;break
            d=json.loads(hit[1]);idx=(d.get('question') or {}).get('imageIndex')
            if idx is not None and idx!=i:continue
            views=d.get('views')or[d]
            v=views[i] if i<len(views) else views[0] if len(views)==1 else {}
            expected=a['payload']['view']
            if (v.get('source')!=expected['source'] or v.get('sha256')!=expected['sha256']
                    or (v.get('observedAt') or d.get('targetObservedAt') or expected['observedAt'])!=expected['observedAt']):
                ok=False;break
            refs.append(ident)
        if not ok or not refs:
            unresolved.append(row[0]);continue
        checked+=1
        if original==refs:continue
        changed.append((row[0],len(original),len(refs)))
        if apply:c.execute('insert or ignore into image_evidence_v1 values(?,?)',(row[0],json.dumps(refs)))
    return dict(checked=checked,changed=changed,unresolved=unresolved)
