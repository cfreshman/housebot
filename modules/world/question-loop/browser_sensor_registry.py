"""Registered external sensor capabilities; enrollment is not proof of live media."""
import json,re
from pathlib import Path
BROWSER=re.compile(r'^browser-[0-9a-f]{24}$')
SAFE=re.compile(r'^[a-z][a-z0-9-]{0,63}$')
def sources(state,kind=None):
    state=Path(state);rows={}
    try:items=json.loads((state/'browser-sensors.json').read_text(encoding='utf-8-sig')).get('sources',[])
    except (OSError,ValueError,TypeError):items=[]
    for x in items:
        if isinstance(x,dict) and isinstance(x.get('id'),str) and BROWSER.fullmatch(x['id']):rows[x['id']]=x
    for path in (state/'local-camera-sensors').glob('*.json'):
        try:
            x=json.loads(path.read_text(encoding='utf-8-sig'))
            if x.get('schema')==1 and x.get('kind')=='camera' and x.get('transport')=='enrolled-native-mtls' and SAFE.fullmatch(path.stem) and x.get('id')==path.stem and x['id'] not in rows:rows[x['id']]=x
        except (OSError,ValueError,TypeError):continue
    return tuple(x for x in rows.values() if kind is None or x.get('kind')==kind)
def ids(state,kind=None):return tuple(x['id'] for x in sources(state,kind))
