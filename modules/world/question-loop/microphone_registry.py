import json,re
from pathlib import Path
DEFAULT=('pc-mic','pc-mic-echo-cancelled','pc-mic-postgain')
SAFE=re.compile(r'[a-z][a-z0-9-]{0,63}$')
def source_ids(state):
    """Registered microphone identifiers; not proof of availability."""
    ids=list(DEFAULT)
    try:
        cfg=json.loads((Path(state)/'remote-microphones.json').read_text(encoding='utf-8-sig'))
        for item in cfg.get('sources',[]):
            src=item.get('id')
            if isinstance(src,str) and SAFE.fullmatch(src) and item.get('kind')=='microphone' and src not in ids:ids.append(src)
    except (OSError,ValueError,TypeError):pass
    from browser_sensor_registry import ids as browser_ids
    ids.extend(x for x in browser_ids(state,"microphone") if x not in ids)
    return tuple(ids)
