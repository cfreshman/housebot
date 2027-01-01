"""Read-only agreement between proposed regions on a single selected raster.

Each foreground pixel is counted once. The optional comparison never suppresses a
region, assigns an identity, or turns a detector score into a depth measurement.
"""
from itertools import combinations
import math

def footprint(item):
    from mask_geometry import decode_mask
    import numpy as np
    p=item['payload'];m=p['measurement']
    l,t,r,b=m['bounds'];x,y,u,v=m['cropBounds'];width,height=m['parentSize']
    if not all(type(z)is int for z in [l,t,r,b,x,y,u,v,width,height]):raise ValueError('pixel units')
    raster=decode_mask(p['mask'])
    if (item['kind']!='mask' or item['geometryType']!='mask2d' or
        item['geometryId']!=item['artifactId'] or
        p['mask']['sha256']!=m['maskSha256'] or item['maskSha256']!=m['maskSha256'] or
        item['bounds']!=m['bounds'] or item['parentSize']!=m['parentSize'] or
        not (0<=x<=l<r<=u<=width and 0<=y<=t<b<=v<=height) or
        raster.shape!=(v-y,u-x)):raise ValueError('mask coordinate mismatch')
    cut=raster[t-y:b-y,l-x:r-x]
    area=int(np.count_nonzero(cut))
    if not area or area!=item['area'] or area!=m['area'] or area!=int(np.count_nonzero(raster)):
        raise ValueError('mask support mismatch')
    view=p['view']
    if not (item['source'] and view['source']==item['source'] and view['observedAt']==item['observedAt']):
        raise ValueError('mixed source')
    basis=(item['senseRequestId'],item['source'],item['observedAt'],view['sha256'],width,height)
    return basis,(l,t,r,b),cut.copy(),area

def compare(left,right):
    import numpy as np
    a,(l,t,r,b),maskA,sizeA=left
    c,(x,y,u,v),maskB,sizeB=right
    if a!=c:return None
    i=max(l,x);j=max(t,y);w=min(r,u)-i;h=min(b,v)-j
    if w<=0 or h<=0:return None
    shared=int(np.count_nonzero(maskA[j-t:j-t+h,i-l:i-l+w]&maskB[j-y:j-y+h,i-x:i-x+w]))
    if not shared:return None
    return dict(sharedPixels=shared,intersectionOverUnion=round(shared/(sizeA+sizeB-shared),6),
        fractionOfFirst=round(shared/sizeA,6),fractionOfSecond=round(shared/sizeB,6))

def present(result,records,requested=None):
    try:
        items=[x for x in records if x.get('kind')=='mask']
        if len(items)<2:return result
        # Index by slots in the immutable request, never by the order in which
        # the model described them. Wide disjoint boxes are rejected cheaply.
        prepared=[(v,footprint(v)) for v in items]
        pairs=[]
        for (left,a),(right,b) in combinations(prepared,2):
            if requested is not None and left['artifactId'] not in requested and right['artifactId'] not in requested:continue
            values=compare(a,b)
            if values:pairs.append(dict(slots=[left['slot'],right['slot']],labels=[left['label'],right['label']],**values))
        if not pairs:return result
        pairs.sort(key=lambda x:(-x['intersectionOverUnion'],x['slots']))
        return {**result,'maskOverlap':dict(pairs=pairs,
           meaning='Shared foreground pixels between mask slots on this exposure. Different labels can describe nearly the same pixels. A small region inside another can also be a separate object or a part. These measurements establish neither identity nor object count.')}
    except (ImportError,TypeError,ValueError,KeyError,IndexError,ArithmeticError,AttributeError):
        return result
