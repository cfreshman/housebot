"""Measured scope of one ordered still-image selection. No pixels or model calls."""
from collections import defaultdict
import re


def _selection_key(view):
    clock=view.get('clock') or view.get('captureClock') or {}
    digest=view.get('parentSha256') or (view.get('sha256') if not view.get('region') else None)
    if not (isinstance(digest,str) and re.fullmatch('[a-f0-9]{64}',digest)
            and view.get('source') and view.get('observedAt')):
        return None
    return (view['source'],view['observedAt'],digest,view.get('lensEpoch'),
            clock.get('decoderEpoch'),clock.get('transportEpoch'))


def _bounds(view):
    crop=view.get('region') or {}
    size=crop.get('parentSize') if crop else [view.get('width'),view.get('height')]
    if not (isinstance(size,(list,tuple)) and len(size)==2 and all(type(n) is int and n>0 for n in size)):
        return None
    w,h=size
    box=crop.get('pixelBounds') if crop else (0,0,w,h)
    if not (isinstance(box,(list,tuple)) and len(box)==4 and all(type(n) is int for n in box)):
        return None
    l,t,r,b=box
    if not(0<=l<r<=w and 0<=t<b<=h):return None
    return (w,h),tuple(box)


def union_area(boxes):
    """Exact area in integer parent pixels, counting intersecting crops just once."""
    xx=sorted({x for l,t,r,b in boxes for x in (l,r)})
    total=0
    for left,right in zip(xx,xx[1:]):
        bottom=0
        for top,end in sorted((t,b) for l,t,r,b in boxes if l<right and r>left):
            total+=(right-left)*max(0,end-max(bottom,top))
            bottom=max(bottom,end)
    return total


def image_inputs(frame):
    views=frame.get('views') or []
    if frame.get('mode')!='current selected images' or len(views)<2:
        return None
    isolated=frame.get('presentationMode')=='indexed-one-still-v1'
    out={'selectedViews':len(views),'viewIndexes':'zero-based in frame.views',
         'presentedTogether':not isolated,
         'inputScope':('One still per provider input.' if isolated else
                       'All selected views were presented together. An image index identifies a target within that input.')}
    parents=defaultdict(list)
    missing=[]
    for i,v in enumerate(views):
        key=_selection_key(v)
        if key is None:missing.append(i)
        else:parents[key].append(i)
    out['identifiedParents']=len(parents)
    if missing:out['unidentifiedViewIndexes']=missing
    shared=[]
    for indexes in parents.values():
        if len(indexes)<2:continue
        row={'indexes':indexes}
        regions=[_bounds(views[i]) for i in indexes]
        if all(regions) and len({r[0] for r in regions})==1:
            boxes=[r[1] for r in regions]
            unique=union_area(boxes)
            areas=[(r-l)*(b-t) for l,t,r,b in boxes]
            row['uniqueParentPixels']=unique
            row['overlapFractionPerView']=[round(1-(unique-union_area(boxes[:i]+boxes[i+1:]))/area,4)
                                           for i,area in enumerate(areas)]
        shared.append(row)
    if shared:
        out['sameParent']=shared
        out['overlapMeaning']='Fraction of each crop also selected in other views of the same frame, in index order. One frame records one instant.'
    return out
