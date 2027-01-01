"""Registered paired browser sensor capabilities; registration is not proof of live media."""
import json,re
from pathlib import Path
ID=re.compile(r'^browser-[0-9a-f]{24}$')
def sources(state,kind=None):
    try:rows=json.loads((Path(state)/'browser-sensors.json').read_text(encoding='utf-8-sig')).get('sources',[])
    except (OSError,ValueError,TypeError):return ()
    return tuple(x for x in rows if isinstance(x,dict) and isinstance(x.get('id'),str) and ID.fullmatch(x['id']) and (kind is None or x.get('kind')==kind))
def ids(state,kind=None):
    return tuple(x['id'] for x in sources(state,kind))
