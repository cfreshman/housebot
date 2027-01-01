"""Compare selected image parents on a single authorized result page. No media I/O."""
from collections import defaultdict
import re

from image_input_scope import _bounds, _selection_key


def visual_lineage(records,*,collection,matched=None):
    """Group by exact parent and participant rows, without double-counting crops."""
    parents=defaultdict(dict)
    for i,record in enumerate(records):
        frame=record.get('frame') or {}
        views=frame.get('views') or ([frame] if not frame.get('audioCoverage') else [])
        for j,view in enumerate(views):
            if matched is not None and j not in matched[i]:continue
            try:
                key=_selection_key(view)
                bounds=_bounds(view)
                if not key or not bounds:continue
                size,box=bounds
                clock=view.get('clock') or view.get('captureClock') or {}
                pts=tuple(clock.get(k) for k in ('sourcePts','sourceTimebaseNumerator','sourceTimebaseDenominator'))
                # Match the exact submitted parent, raster and available epoch clocks.
                # A crop may have the same bounds as the full image but a new JPEG.
                sample=view.get('sha256')
                if not isinstance(sample,str) or not re.fullmatch('[a-f0-9]{64}',sample):continue
                parents[(key,size,pts)].setdefault(i,set()).add((box,sample))
            except (ValueError,TypeError,AttributeError,IndexError):
                continue
    shared={}
    for ((src,at,*_),size,pts),users in parents.items():
        if len(users)<2:continue
        ids=tuple(sorted(users))
        item=shared.setdefault((src,ids),dict(source=src,rowIndexes=list(ids),sharedParentCount=0,
                                              sameAreaSetCount=0,sameSampleSetCount=0))
        item['sharedParentCount']+=1
        regions=[{box for box,_ in parts}for parts in users.values()]
        item['sameAreaSetCount']+=int(all(r==regions[0] for r in regions[1:]))
        item['sameSampleSetCount']+=int(all(parts==users[ids[0]] for parts in users.values()))
    if not shared:return {}
    return {'sharedImageParents':{
        'collection':collection,'groups':list(shared.values()),
        'basis':'Zero-based page indexes. Each source frame counts once for its exact group of rows. Area compares selected pixel bounds. Sample also requires identical image digests before video packaging. Common parents may contain different crops. Missing matches cannot establish independence.'}}
