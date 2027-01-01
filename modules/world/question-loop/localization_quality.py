"""Numeric support for an individual predicted rectangle on the presented image.

Callers supply authorized, digest-checked records only. This helper never reads
an image, consults a more recent view or infers that two subjects are the same.
"""
import math
from decision_views import selected_view,parent_region
from box_pixels import bounds


def prediction(record):
    try:
        return _prediction(record)
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):
        # Optional legacy localization fields cannot remove existing geometry.
        return None


def _prediction(record):
    if record['question']['type']!='box' or record['answer']['type']!='box':return None
    view=selected_view(record,None)
    if not view:return None
    # Same target and normalized inverse crop as the optical geometry path.
    parent_region(record,view)
    answer=record['answer']
    rect,parent=bounds(view,answer['box'])
    l,t,r,b=rect
    w,h=view['width'],view['height']
    if not (type(w) is int and type(h) is int and 0<=l<r<=w and 0<=t<b<=h):
        return None
    result={'parentPixelBounds':parent,'submittedPixelFraction':round((r-l)*(b-t)/(w*h),6)}
    box=answer['box']
    result['predictedCenterXYpx']=[round(parent[0]-l+w*(box['left']+box['right'])/2,6),
                                  round(parent[1]-t+h*(box['top']+box['bottom'])/2,6)]
    quality=answer.get('confidence')
    if (answer.get('confidenceType')=='predicted_iou' and type(quality) in (float,int)
            and math.isfinite(quality) and 0<=quality<=1):
        result['modelPredictedIoU']=round(quality,6)
    return result
