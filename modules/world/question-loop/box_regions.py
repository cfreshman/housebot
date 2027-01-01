"""Class-free, conditional color support inside one original measured Box.

An appearance group can join separate objects or split one. It is an optional
selection, not a new semantic detection or independent confirmation of the box.
"""
from hashlib import sha256

def group(raw,bounds):
    import numpy as np,cv2
    cv2.setNumThreads(1)
    image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
    if image is None:raise ValueError('invalid source raster')
    h,w=image.shape[:2]
    left,top,right,bottom=bounds
    if not (0<=left<right<=w and 0<=top<bottom<=h):raise ValueError('box outside original pixels')
    s=min(1.,480/max(h,w));shape=(max(1,round(s*w)),max(1,round(s*h)))
    grid=cv2.resize(image,shape,interpolation=cv2.INTER_AREA)if s<1 else image
    labels=cv2.ximgproc.segmentation.createGraphSegmentation(.8,75,20).processImage(grid)
    original=np.zeros((h,w),np.uint8);original[top:bottom,left:right]=1
    area=np.bincount(labels.ravel())
    interior=cv2.resize(original,shape,interpolation=cv2.INTER_NEAREST_EXACT).astype(bool)
    votes=np.bincount(labels[interior],minlength=len(area))
    chosen=(2*votes>=area)&(area>0)
    pixels=cv2.resize(chosen[labels].astype(np.uint8),(w,h),interpolation=cv2.INTER_NEAREST_EXACT)
    selected=(pixels&original).astype(bool)
    metadata=dict(method='box-color-regions-v1',implementation='OpenCV graph segmentation',
        version=cv2.__version__,sigma=.8,k=75,minSize=20,workingSize=list(shape),imageSize=[w,h],
        inputBounds=list(bounds),groups=int(chosen.sum()),gridCellsInBox=int(interior.sum()),
        occupiedPixels=int(selected.sum()),boxPixels=(right-left)*(bottom-top),
        meaning='Union of color regions with at least half their sampled pixels in this box, clipped to the box. May select background or object parts. Derived from the same pixels, not corroboration of identity.')
    return selected,metadata

def measured(state,db,args,allowed):
    import sensory_workspace as sw
    if args.get('region')is not None or args.get('source')or args.get('senseRequestId'):
        raise ValueError('select one original Box artifact for color grouping')
    _,items=sw._selected(state,args,allowed)
    if len(items)!=1 or items[0].get('kind')!='box' or items[0].get('geometryType')!='box2d':
        raise ValueError('select one original Box artifact for color grouping')
    item=items[0]
    with sw.connection(state)as c:view,raw=sw._load(c,item,allowed,state=state)
    if view.get('annotated')or (view.get('derivation')or{}).get('format')in('graph','overlay','map'):
        raise ValueError('original source image required')
    fields=sw.sensor_view(view)
    if fields['parentSize']!=item['parentSize']or sha256(raw).hexdigest()!=view['sha256']:
        raise ValueError('original image mismatch')
    l,t,r,b=fields['bounds']
    box=[c-(l,t)[i%2]for i,c in enumerate(item['bounds'])]
    bitmap,meta=group(raw,box)
    if bitmap.shape!=(b-t,r-l):raise ValueError('retained dimensions mismatch')
    meta.update(derivedFromBox=item['artifactId'],parentBoxBounds=item['bounds'])
    proposals=[dict(label='unknown',confidence=None,mask=bitmap)]if bitmap.any()else[]
    result=sw.store_segments(state,db,view,raw,proposals,meta,allowed,[item['artifactId']])
    return result
