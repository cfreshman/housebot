"""Find the canonical file behind a legacy path or a running service."""
import argparse,json,hashlib
from pathlib import Path
from assemble import ROOT,ROOTS,load
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('component',help='Filename, H/ or T/ location, or path inside the unified checkout')
p.add_argument('--installed',type=Path,help='Existing runtime directory containing assembly.json')
a=p.parse_args()
match=a.component.replace('\\','/')
paths=load()
selected=[(k,v) for k,v in paths.items() if k==match or v['file']==match or k.endswith('/'+match)]
if not selected:raise SystemExit('No selected source has that name')
receipt=json.loads((a.installed/'assembly.json').read_bytes()) if a.installed else {}
for k,item in selected:
    output={'key':k,'source':item['file'],'template':bool(item.get('bindings'))}
    if a.installed:
        override=receipt.get('componentPaths',{}).get(k)
        path=a.installed/ROOTS[k[0]]/(override['relative'] if override else k[2:])
        expected=receipt['files'].get(k) or receipt.get('external',{}).get(k)
        if override:
            expected=override['sha']
            output.update(release=override['plan'])
        output.update(installed=str(path),matches=path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==expected,
                      nativeReference=k in receipt.get('external',{}),installationAdapted=k in receipt.get('windowsAdapters',{}))
    print(json.dumps(output))
