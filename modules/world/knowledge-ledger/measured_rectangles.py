"""Image-coordinate comparisons of measured camera areas. Never identify or track objects."""
import json


def _measurement(row,view):
    if row['source_kind']!='decision_evidence':return None
    m=json.loads(row['metadata']);d=m.get('boxMeasurement')
    if not isinstance(d,dict) or (m.get('question') or {}).get('type')!='box':return None
    views=m.get('views') or [m]
    if len(views)!=1:return None
    source=views[0]
    if (d.get('imageIndex')!=(m.get('question') or {}).get('imageIndex',0)
            or d.get('source')!=view['source'] or d.get('parentSha256')!=view['parent']
            or d.get('submittedSha256')!=source.get('sha256')
            or d.get('observedAt')!=source.get('observedAt')):return None
    x,y,r,b=d['parentPixelBounds']
    l,t,u,v=view['bounds']
    if not (l<=x<r<=u and t<=y<b<=v and all(type(n) is int for n in (x,y,r,b))):return None
    if d['inputPixelBounds']!=[x-l,y-t,r-l,b-t]:return None
    a=d['appearance']
    if a.get('schema')!=1 or a['pixels']!=(r-x)*(b-y):return None
    return d['parentPixelBounds'],a


def measured_regions(first,second,earlier,later,basis):
    """Measurements can compare areas only within the same registered raster."""
    if (basis not in ('sameFrame','frameAligned') or earlier['source']!=later['source']
            or earlier['size']!=later['size']):return None
    try:
        aa=_measurement(first,earlier);bb=_measurement(second,later)
        if not aa or not bb:return None
        (x,y,r,b),a=aa
        (i,j,u,v),z=bb
        area=max(0,min(r,u)-max(x,i))*max(0,min(b,v)-max(y,j))
        union=a['pixels']+z['pixels']-area
        result=dict(parentRaster=list(earlier['size']),intersectionPixels=area,
                    boxPixelIoU=round(area/union,6),elapsedReceiverSeconds=round(later['at']-earlier['at'],6),
                    earlierMedianMaxChannel8=a['maxChannel8']['p50'],laterMedianMaxChannel8=z['maxChannel8']['p50'],
                    earlierHue=a['hue'],laterHue=z['hue'],
                    note='Predicted rectangles include background. Overlap and camera RGB cannot verify identity, continuity, motion or power.')
        if area and a['hue']['degrees'] is not None and z['hue']['degrees'] is not None:
            result['hueDifferenceDegrees']=round((z['hue']['degrees']-a['hue']['degrees']+180)%360-180,2)
        return result
    except (ValueError,KeyError,TypeError,IndexError,ArithmeticError,AttributeError):
        return None


def compare_predictions(earlier,later,basis):
    if (basis not in ('sameFrame','frameAligned','sharedOpticalReference') or earlier['source']!=later['source']
            or earlier['size']!=later['size']):return None
    aa,bb=earlier.get('localization'),later.get('localization')
    if not aa or not bb:return None
    x,y,r,b=aa['parentPixelBounds']
    i,j,u,v=bb['parentPixelBounds']
    area=max(0,min(r,u)-max(x,i))*max(0,min(b,v)-max(y,j))
    union=(r-x)*(b-y)+(u-i)*(v-j)-area
    # Integer pixels touched by each predicted box on the common parent raster.
    # A small object near a large area can have little IoU even when most of
    # the small box falls inside the large one.
    centerFields={}
    if aa.get('predictedCenterXYpx') and bb.get('predictedCenterXYpx'):
        centerFields['centerDeltaXYpx']=[round(b-a,4) for a,b in zip(aa['predictedCenterXYpx'],bb['predictedCenterXYpx'])]
    return dict(earlier=aa,later=bb,boxPixelIoU=round(area/union,6),**centerFields,
                intersectionPixels=area,earlierFractionInsideLater=round(area/((r-x)*(b-y)),6),
                laterFractionInsideEarlier=round(area/((u-i)*(v-j)),6),
                boundsMeaning='Area counts touched parent pixels with exclusive right and bottom edges and may include background. Center delta uses continuous predicted edges, later minus earlier.',
                elapsedReceiverSeconds=round(later['at']-earlier['at'],6),
                note='Pixel IoU compares two predicted rectangles on the parent raster. Each model score estimates localization quality against an unseen reference. Neither verifies identity, continuity or movement.')
