"""Read two original, authorized image predictions without selecting a new exposure."""
import sys
import math
from pathlib import Path

from decision_views import selected_view
from localization_quality import prediction
from spatial_ray_search import decision_record
from question_evidence import stamp


def _cross_view(state, observations, allowed, dbs):
    from spatial_ray_search import decision_ray
    from rectangle_bounds import rectangular_support
    try:
        rays=[decision_ray(state,t['decisionEvidenceId'],t['source'],allowed,dbs)for t in observations]
    except (ValueError,KeyError,TypeError,OSError):
        return dict(status='indeterminate',reason='two exact retained optical witnesses required')
    map_id=rays[0]['mapTransformSha256']
    support=rectangular_support(state,rays[0],rays[1],map_id)
    raw=(support.get('rectangle')or{}).get('commonPoint')or{}
    padded=(support.get('withRecordedPadding')or{}).get('commonPoint')or{}
    result=dict(status=padded.get('status','indeterminate'),mapTransformSha256=map_id,
                coordinateFrame='station-display',units='unscaled map units',
                identityVerified=False,exposureSynchronizationVerified=False,
                receiverSeparationSeconds=support.get('receiverSeparationSeconds'))
    if raw:result['predictedRegions']=raw
    if padded:result['withSearchMargins']=padded
    if result['status']=='conditional-outer-bound':
        lo,hi=padded['lowerXYZ'],padded['upperXYZ']
        center=[(x+y)/2 for x,y in zip(lo,hi)]
        radius=math.dist(lo,hi)/2
        if radius>0 and math.isfinite(radius):
            result['searchRegion']={'point':center,'radius':math.nextafter(radius,math.inf)}
        result['meaning']='A point visible in both padded regions would have to lie inside these bounds. The enclosing sphere is only a search region. Do not record its center as an object location.'
    elif result['status']=='disjoint-under-model':
        result['meaning']='No single point fits both regions even with the recorded search margins. Different visible parts, motion or a poor prediction could explain this.'
    elif result['status']=='no-finite-outer-bound':
        result['meaning']='The two regions do not constrain a finite outer search region under this model.'
    else:
        result['reason']=support.get('reason') or (support.get('withRecordedPadding')or{}).get('issues') or 'usable viewing bounds unavailable'
    return result


def compare_boxes(identities,allowed,decision_dbs,*,state=None):
    if not isinstance(identities,list) or len(identities)!=2:
        raise ValueError('two decision IDs required')
    k=str(Path(__file__).resolve().parents[1]/'knowledge-ledger-stage')
    if k not in sys.path:sys.path.append(k)
    from camera_coverage import _basis,_frame
    from measured_rectangles import compare_predictions
    from observed_relations import recognition,relation
    records=[];rows=[]
    for i,eid in enumerate(identities):
        record=decision_record(eid,decision_dbs)
        if record['answer'].get('type')!='box':
            raise ValueError('choose two box decisions')
        view=selected_view(record,None)
        if not view or view['source'] not in allowed:
            raise ValueError('source not available to this tool scope')
        loc=prediction(record)
        fields=_frame(view,stamp(record['observedAt']))
        if not loc or not fields or view['observedAt']!=record['observedAt']:
            raise ValueError('unusable box geometry')
        records.append(record)
        fields['localization']=loc
        rows.append((fields,dict(inputIndex=i,decisionEvidenceId=eid,source=view['source'],
                                  observedAt=view['observedAt'],parentSize=list(fields['size']),
                                  submittedPixelBounds=list(fields['bounds']))))
    rows.sort(key=lambda r:r[0]['at'])
    (a,left),(b,right)=rows
    basis=('differentCameras' if a['source']!=b['source'] else
           'differentRasters' if a['size']!=b['size'] else _basis(a,b))
    out=dict(schema=1,operation='compare_boxes',basis=basis,observations=[left,right],
             coordinateFrame='parent image pixels, top-left origin, x right and y down',
             order='Earlier and later follow receiver times. Equal times keep input order.',
             identityVerified=False)
    for fields,public in rows:
        rec=records[public['inputIndex']]
        vote=recognition(state,public['decisionEvidenceId'],rec,allowed,decision_dbs)
        if vote:public['recognition']=vote
    if any(v.get('recognition')for v in (left,right)):
        out['recognitionBasis']='A matching judgment from the same request and image. The model also returns a box when it answers unseen. A rectangle alone does not establish presence.'
    if basis=='differentCameras' and state is not None:
        for fields,public in rows:
            public['predictedPixelBounds']=fields['localization']['parentPixelBounds']
            if 'modelPredictedIoU'in fields['localization']:
                public['modelPredictedIoU']=fields['localization']['modelPredictedIoU']
        world=_cross_view(state,[left,right],allowed,decision_dbs)
        if world.get('mapTransformSha256'):out['mapTransformSha256']=world['mapTransformSha256']
        return dict(out,status='cross-view-constraints' if world['status']!='indeterminate'else'not-comparable',
                    commonPoint=world,note='The cameras have different pixel coordinates. World constraints assume one shared point and the saved optical models. The margins do not measure all error.')
    if basis in ('unknown','conditional') and state is not None:
        try:
            from observed_targets import shared_reference
            proof=shared_reference([selected_view(r,None)for r in records],state)
        except (ImportError,OSError,ValueError,KeyError,IndexError,TypeError,AttributeError,OverflowError,ArithmeticError):
            proof=None
        if proof:
            basis='sharedOpticalReference'
            out.update(basis=basis,opticalComparison=proof)
    comparison=compare_predictions(a,b,basis)
    if comparison is None:
        return dict(out,status='not-comparable',note='Pixel displacement needs the same exposure or separately verified alignment of the same camera and raster.')
    # Gaps use the same touched-pixel windows as pixel IoU. Centers use the
    # continuous predicted edges so rounding cannot displace an apparent center.
    # Keep temporal camera alignment and same-exposure relations distinct.
    if basis=='sameFrame':
        item=relation([records[v['inputIndex']]for v in (left,right)],a['size'])
        if item:comparison['imageRelation']=item
    first=comparison['earlier']['parentPixelBounds']
    second=comparison['later']['parentPixelBounds']
    gap=[max(0,first[n]-second[n+2],second[n]-first[n+2]) for n in (0,1)]
    comparison.update(axisGapsXYpx=gap,minimumRectangleDistancePx=round(math.hypot(*gap),4),
                      centerDistancePx=round(math.hypot(*comparison['centerDeltaXYpx']),4))
    out['viewpointBasis']=('one recorded exposure' if basis=='sameFrame' else
                           'one registered viewpoint across exposures, no measured stereo baseline')
    return dict(out,status='image-comparison',predictedBoxes=comparison)
