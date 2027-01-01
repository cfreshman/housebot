"""Compact map appearance evidence; no live identity inference or raw vectors in queries."""
import hashlib,json
from pathlib import Path

def fingerprint(node):
    if node.get('state')!='mapped-candidate':return None
    v={k:node.get(k) for k in ('id','label','geometryStatus','method','outline','reprojection')}
    return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()

def matching_profiles(nodes,document):
    if not isinstance(document,dict) or document.get('schema')!='housebot-map-appearance-evidence-v1':return {}
    if not isinstance(document.get('profiles'),list):return {}
    byid={n.get('id'):n for n in nodes}
    out={}
    for p in document['profiles']:
        if not isinstance(p,dict):continue
        n=byid.get(p.get('id'))
        if not n or fingerprint(n)!=p.get('geometryFingerprint'):continue
        if p.get('label')!=n.get('label'):continue
        fields=('id','label','model','modelSha256','method','fitViewCount','heldoutViewCount','heldoutResults','archiveRegistrySha256','note')
        out[p['id']]={k:p.get(k) for k in fields}
    return out

def load_appearance(path):
    try:return json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError,ValueError,TypeError):return None
