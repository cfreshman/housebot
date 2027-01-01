"""Assemble the reviewed deployed client sources without a live web fetch."""
import argparse,hashlib,json
from pathlib import Path
from assemble import ROOT,safe,render
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('destination',type=Path)
parser.add_argument('--existing',type=Path,help='Operator-only baseline for same-home installation values')
a=parser.parse_args()
out=a.destination.resolve()
if out.exists() or out.is_relative_to(ROOT):raise SystemExit('Use a fresh external destination')
out.mkdir(mode=0o700,parents=True)
rows=json.loads((ROOT/'modules/browser.json').read_bytes())
hashes={}
for key,row in rows.items():
    template=safe(ROOT,row['file']).read_bytes()
    fields=row.get('bindings',[])
    if fields and a.existing:
        prior=safe(a.existing.resolve(),key).read_bytes()
        if hashlib.sha256(prior).hexdigest()!=row['sha']:raise ValueError('Unexpected prior asset '+key)
        source=prior.decode('utf-8-sig')
        text=template.decode('utf8')
        for b in fields:
            start=b['start']
            text=text.replace('__HB_'+b['key']+'__',source[start:start+b['length']])
        result=text.encode('utf8')
        if '__HB_' in text:raise ValueError('Unknown binding '+key)
    else:
        result=render(template,fields,out,{})
    path=safe(out,key)
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open('xb') as f:f.write(result)
    hashes[key]=hashlib.sha256(result).hexdigest()
print('Assembled',len(hashes),'browser sources. Private configuration mode:',bool(a.existing))
