"""Compare selected working copies in memory. No original values or file bodies are exported."""
import argparse
import json
from pathlib import Path
from hashlib import sha256

repo=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--home',type=Path,required=True)
parser.add_argument('--platform',type=Path,required=True)
options=parser.parse_args()
roots={'H':options.home.resolve(),'T':options.platform.resolve()}
layout=json.loads((repo/'modules/layout.json').read_bytes())
index=repo/'modules/revisions.json'
published=json.loads(index.read_bytes()) if index.exists() else {}
revised=[]
index=repo/'modules/revisions.json'
published=json.loads(index.read_bytes()) if index.exists() else {}
revised=[]
index=repo/'modules/revisions.json'
published=json.loads(index.read_bytes()) if index.exists() else {}
revised=[]
drift=[]
verified=0
observed=0
cache={}
for key,row in layout.items():
    root=roots[key[0]]
    name=key[2:]
    # Twelve paths were generalized to hide operator or transient run labels.
    # Select only the matching original code by its reviewed digest.
    pattern=name.replace('compile-pause-ingress/','compile-pause-*/').replace('remote-mac','*').replace('org.owner.','org.*.')
    candidates=[root/name] if pattern==name else list(root.glob(pattern))
    matched=False
    for source in candidates:
        if not source.is_file() or source.is_symlink():continue
        raw=source.read_bytes()
        if sha256(raw).hexdigest()!=row['sha']:continue
        matched=True
        if row['file'] not in cache:
            cache[row['file']]=(repo/row['file']).read_bytes()
        canonical=cache[row['file']]
        if row['file'] in published:
            if sha256(canonical).hexdigest()!=published[row['file']]:
                drift.append(key)
                break
            revised.append(key)
            verified+=1
            observed+=int(row.get('observed',False))
            break
        if row['file'] in published:
            if sha256(canonical).hexdigest()!=published[row['file']]:
                drift.append(key)
                break
            revised.append(key)
            verified+=1
            observed+=int(row.get('observed',False))
            break
        if row['file'] in published:
            if sha256(canonical).hexdigest()!=published[row['file']]:
                drift.append(key)
                break
            revised.append(key)
            verified+=1
            observed+=int(row.get('observed',False))
            break
        if row.get('bindings'):
            before=raw.decode('utf-8-sig')
            expanded=canonical.decode('utf8')
            for binding in row['bindings']:
                i=binding['start']
                expanded=expanded.replace('__HB_'+binding['key']+'__',before[i:i+binding['length']])
            canonical=expanded.encode('utf8')
        if canonical!=raw:raise SystemExit('Non-reversible module: '+key)
        verified+=1
        observed+=int(row.get('observed',False))
        break
    if not matched:drift.append(key)
print(json.dumps(dict(verified=verified,observed=observed,reviewedRevisions=len(revised),drift=drift),indent=2))
if drift:raise SystemExit(1)
