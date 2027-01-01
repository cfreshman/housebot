"""One object, many observations. Read-only interpretation of the indexed results.

No camera acquisition, inference or pin writes here. The agent adapter has
already obtained target-specific answers, or requested exact historical IDs.
"""
import json
import math
from pathlib import Path
import sys

Q=Path(__file__).resolve().parent
for folder in (Q,Q.parent/'knowledge-ledger-stage'):
    if str(folder) not in sys.path:sys.path.append(str(folder))

from decision_views import selected_view
from spatial_ray_search import decision_ray,decision_record
from spatial_query import map_transform

from question_evidence import stamp
from companion_measurement import lookup
from box_comparison import compare_boxes
from sensory_workspace import config
from object_catalog import measure

_RECOVER=(OSError,KeyError,TypeError,IndexError,ValueError,AttributeError,ArithmeticError)
_YES={'standing','visible','partial'}


def _point(x):
    return isinstance(x,(tuple,list)) and len(x)==3 and all(type(n)in(float,int) and math.isfinite(n) for n in x)


def _basis(state):
    tr,_,identity=map_transform(state)
    from position_radius import scale_fields
    return dict(coordinateFrame='station-display',units=tr['units'],mapTransformSha256=identity,**scale_fields(state,identity))


def _unpaired(state,identity,record,view,allowed,paths):
    """A custom Box is a measurement, not a positive visibility judgment."""
    from localization_quality import prediction
    from observed_relations import _same_presentation
    import sensory_workspace as sw
    # A custom Box can also be called "Visible extent". Only an actual
    # linked pair can convey recognition. Neither wording nor shape can.
    loc=prediction(record)
    if not loc:raise ValueError('invalid original Box')
    # The shared historical resolver gives an exact descriptor backed by
    # the original world filing. It refuses to replace damaged live entries.
    from legacy_reference import prior
    legacy=prior(state,None,identity,allowed,required=True)
    with sw.connection(state)as c:
        box=legacy[1][0] if legacy else sw._artifact(c,identity,allowed)
        if (box.get('kind')!='box' or box['payload'].get('decisionEvidenceId')!=identity
            or box.get('source')!=view['source'] or box.get('observedAt')!=view['observedAt']
            or not box.get('geometryId') or loc['parentPixelBounds']!=box.get('bounds')):
            raise ValueError('unbound extent')
        if legacy:
            if not box['payload'].get('legacyProjection') or box['senseRequestId']!=identity:raise ValueError('unverified history')
            group=dict(kind='ask_decision',artifactIds=[box['artifactId']],sources=box['sources'],senseRequestId=identity)
        else:
            group=sw._request(c,box['senseRequestId'],allowed)
        if (group['kind']!='ask_decision' or box['artifactId'] not in group['artifactIds']
            or not set(group['sources'])<=set(allowed)):raise ValueError('outside original group')
        companions=[]
        for key in group['artifactIds']:
            if key==box['artifactId']:continue
            row=sw._artifact(c,key,allowed)
            if row.get('kind') not in ('choice','noul','score') or row.get('senseRequestId')!=group['senseRequestId']:continue
            ident=row['payload'].get('decisionEvidenceId')
            if not ident:continue
            item=decision_record(ident,paths)
            if item.get('model')!=record.get('model') or not _same_presentation(record,item):continue
            q=item['question'];a=item['answer']
            if q.get('type')!=row['kind'] or a.get('type')!=row['kind']:continue
            companions.append(dict(decisionEvidenceId=ident,subject=q.get('subject'),attribute=q.get('attribute'),
                   answer=a,criteria=q.get('criteria')))
    result=dict(source=view['source'],observedAt=view['observedAt'],askedAbout=record['question']['subject'],
        recognition='unassessed',boxDecisionId=identity,box=record['answer']['box'],
        coordinateFormat='normalized XYXY within this selected image',
        parentPixelBounds=loc['parentPixelBounds'],parentSize=box['parentSize'],
        modelPredictedIoU=loc.get('modelPredictedIoU'),geometryId=box['geometryId'],
        senseRequestId=group['senseRequestId'],choiceInputs=sorted(group['sources']),
        frameHash=view['sha256'],parentHash=view.get('parentSha256')or view['sha256'],
        sameImageJudgments=companions,
        recognitionBasis='No standardized visibility pair. The accompanying judgments share the exact image and request but may concern a different thing. Check subject, criteria and outcome before using a point.')
    if view.get('region'):result['crop']=view['region'].get('normalized')
    return record,result


def _facts(state,identity,allowed,selected,paths):
    record=decision_record(identity,paths)
    view=selected_view(record,None)
    if record['answer']['type']!='box' or not view or view.get('annotated') or view['source'] not in selected:
        raise ValueError('outside selection')
    # A joined answer can have used other inputs. Never expose its text or
    # probabilities without the original group scope.
    allowed=set(allowed)
    if view['source'] not in allowed:raise ValueError('unauthorized')
    pair=lookup(state,identity,sorted(allowed))
    if not pair:return _unpaired(state,identity,record,view,allowed,paths)
    if pair['boxDecisionId']!=identity or pair['source']!=view['source']:
        raise ValueError('verified recognition pair required')
    vote=decision_record(pair['visibilityDecisionId'],paths)
    observed=pair['observedAt']
    if observed!=view['observedAt']:raise ValueError('time mismatch')
    inputs=vote['frame'].get('views') or [vote['frame']]
    scope=sorted({v['source'] for v in inputs})
    if not set(scope)<=allowed:raise ValueError('outside group scope')
    result=dict(source=pair['source'],observedAt=observed,askedAbout=pair['target'],
        recognition=pair['recognition'],probabilities=vote['answer']['probabilities'],
        box=record['answer']['box'],coordinateFormat='normalized XYXY within this selected image',
        parentPixelBounds=pair['parentPixelBounds'],parentSize=pair['parentSize'],
        modelPredictedIoU=pair.get('modelPredictedIoU'),geometryId=pair['geometryId'],
        boxDecisionId=identity,visibilityDecisionId=pair['visibilityDecisionId'],
        senseRequestId=pair['senseRequestId'],choiceInputs=scope,
        frameHash=view['sha256'],parentHash=view.get('parentSha256') or view['sha256'])
    # Only judgments which explicitly offered multiple matches can
    # distinguish a single instance. Legacy positives remain uncounted.
    asked='multiple'in vote['question'].get('criteria',{})
    answer=result['recognition']
    result['visibleMatches']=('not-asked' if not asked else 'multiple' if answer=='multiple'
        else 'zero' if answer=='unseen' else 'one' if answer in _YES else 'unclear')
    if result['askedAbout']=='The object described by targetDescription in the supplied context':
        supplied=record['frame'].get('providedState')
        text=supplied.get('targetDescription') if isinstance(supplied,dict) else None
        if isinstance(text,str) and text.strip():result['askedAbout']=text
        else:result['targetDescriptionUnavailable']=True
    if view.get('region'):result['crop']=view['region'].get('normalized')
    if result['recognition']in _YES:result['forExtentClaim']={'evidenceIds':[pair['visibilityDecisionId'],identity]}
    return record,result


def _direction_spread(state,ray,uv):
    """Sensitivity to the stored center alignment margin at the same range."""
    from camera_lens import DIM
    from spatial_query import rays
    from rectangle_bounds import _profile
    import numpy as np
    _,B,th=map_transform(state)
    reg=_profile(state,ray,th,B)
    pad=np.array(ray['paddingNativePx'],float)/DIM
    around=np.clip(np.asarray(uv)+pad*np.array([(i,j)for i in (-1,0,1) for j in (-1,0,1)]),0,1)
    D,ok=rays(around,reg,B)
    if not ok.all():return None
    spread=float(np.max(np.linalg.norm(D-np.array(ray['centerDirectionXYZ']),axis=1)))
    return spread if math.isfinite(spread) else None

def _geometry(state,item,allowed,cfg,paths,basis,cached,observer):
    from placement_options import _candidate
    eid=item['boxDecisionId']
    ray=decision_ray(state,eid,item['source'],allowed,paths)
    if ray['mapTransformSha256']!=basis['mapTransformSha256']:raise ValueError('map changed')
    if ray.get('camera',{}).get('opticalReceipt'):
        item['opticalReceipt']=ray['camera']['opticalReceipt']
    # Use the same calibrated central bearing and the same projection rules
    # the ordinary writer replays from the native ID. The box is in its parent
    # raster here, even when the question was asked of a crop.
    x,y,u,v=ray['region']
    item['ray']={'originXYZ':ray['originXYZ'],'directionXYZ':ray['centerDirectionXYZ'],
                 'parentUV':[(x+u)/2,(y+v)/2],'rayEvidenceSha256':ray['rayEvidenceSha256']}
    try:
        item['ray']['centerSensitivityPerUnit']=_direction_spread(state,ray,item['ray']['parentUV'])
    except _RECOVER:
        item['ray']['centerSensitivityPerUnit']=None
    if not (cached and cached.get('decisionEvidenceId')==eid and cached.get('source')==item['source']
            and cached.get('mapTransformSha256')==basis['mapTransformSha256']
            and cached.get('observedAt')==item['observedAt'] and isinstance(cached.get('options'),list)):
        cached=_candidate(state,ray,cfg,basis,eid,observer=observer,allowed=allowed)
    options=[]
    for opt in cached.get('options',[]):
        if not _point(opt.get('centerXYZ')) or opt.get('arguments',{}).get('decisionEvidenceIds')!=[eid]:continue
        entry={k:v for k,v in opt.items() if k!='arguments'}
        if opt['method']=='scan-surface':
            hit=opt['centerXYZ']
            item['surface']=dict(status='hit',point=hit,firstFace=opt.get('firstFace'),
                distance=math.dist(hit,ray['originXYZ']),crossingGroups=opt.get('groups'),
                meshSha256=cfg.get('scanMesh',{}).get('sha256'),
                basis='First surface in the historical scan. The object can be in front of it.')
        options.append(entry)
    item['alternatives']=options
    if not item.get('surface'):
        reason=cached.get('unavailable',{}).get('scan-surface','no scan result')
        item['surface']=dict(status='miss' if reason=='no historical mesh hit'else'unavailable',reason=reason)
    item['geometryStatus']='registered'
    return ray


def _match(state,one,two,records,allowed,cfg,paths,basis):
    ids=[one['boxDecisionId'],two['boxDecisionId']]
    result=dict(decisionEvidenceIds=ids,sources=[one['source'],two['source']],
        receiverSeparationSeconds=abs(stamp(one['observedAt'])-stamp(two['observedAt'])),synchronizationVerified=False)
    # For retained requests preserve different original target descriptions.
    # Spatial compatibility alone is not permission to treat them as one.
    result['sameTargetText']=' '.join(one['askedAbout'].casefold().split())==' '.join(two['askedAbout'].casefold().split())
    if one.get('targetDescriptionUnavailable') or two.get('targetDescriptionUnavailable'):result['sameTargetText']=False
    checked=compare_boxes(ids,allowed,paths,state=state)
    region=checked.get('commonPoint') or {}
    result.update(status=region.get('status','indeterminate'))
    if region.get('searchRegion'):result['searchRegion']=region['searchRegion']
    if region.get('meaning'):result['meaning']=region['meaning']
    if result['status']!='conditional-outer-bound':return result
    if one['recognition']=='partial'or two['recognition']=='partial':
        result['reason']='A partial extent can shift the center. Inspect the search region only.'
        return result
    if not result['sameTargetText']:
        result['reason']='Original targets differ. Compare the individual estimates and establish correspondence before combining them.'
        return result
    pair,reason=measure(state,[(e,records[e]) for e in ids],'matched-centers',basis,allowed,cfg)
    est=pair['estimate']
    result.update({k:est[k] for k in ('rayAngleMinDegrees','maxRayResidual','rayResiduals','depths') if k in est})
    point=est.get('point')
    if reason or not _point(point):
        result['reason']='No compatible forward center estimate.'
        return result
    # A least-squares point is a useful location only if its forward
    # projection is inside BOTH original predictions, without padding.
    import numpy as np
    from rectangle_bounds import _profile
    from camera_lens import project_display
    _,B,sha=map_transform(state)
    if sha!=basis['mapTransformSha256']:raise ValueError('stale map')
    projections=[]
    for ray in pair['rays']:
        reg=_profile(state,ray,sha,B)
        uv,ok=project_display(np.array([point]),reg,B)
        x,y,u,v=ray['region']
        if not ok[0] or not (x<=uv[0,0]<=u and y<=uv[0,1]<=v):
            result['reason']='Computed point falls outside at least one observed rectangle.'
            return result
        projections.append(uv[0].tolist())
    result.update(point=point,parentUV=projections,
        assumption='Both cameras show the same stationary object and the two centers correspond to the same physical point.')
    return result


def _structure(state,basis,cfg):
    """Only attach the numeric extent for the exact bound structure."""
    from floor_contact import _floor
    try:
        vertices,_,_,meta=_floor(state,basis['mapTransformSha256'],cfg.get('scanMesh'))
        if len(vertices)>=3:
            return {'floor':vertices.tolist(),'structureSha256':meta['structureSha256']}
    except _RECOVER:
        pass
    return None


def resolve(state,requested,identities,allowed,cfg,catalog=None,*,individual=False):
    allowed=set(allowed)
    selected=set(requested)
    if not selected<=allowed:raise ValueError('outside scope')
    paths=[p for p in [cfg.get('evidenceDb')]+[b.get('evidenceDb')for b in (cfg.get('backends')or{}).values()] if p]
    records={};items=[];unavailable=[];pairs=[]
    try:basis=_basis(state)
    except _RECOVER:basis=None
    cache={m['decisionEvidenceId']:m for m in catalog or [] if m.get('decisionEvidenceId')}
    observer=None
    if cfg.get('scanMesh') and any(i not in cache for i in identities):
        try:
            from scan_observer import observation_index
            observer=observation_index(state,cfg['scanMesh'])
        except _RECOVER:pass
    for eid in dict.fromkeys(identities):
        try:record,item=_facts(state,eid,allowed,selected,paths)
        except _RECOVER:
            unavailable.append({'boxDecisionId':eid,'reason':'No authorized Box with a matching original input and usable evidence binding for this selection.'})
            continue
        records[eid]=record
        measured=selected_view(record,None) or {}
        issue=(measured.get('lensContext') or {}).get('cameraGeometryIssue')
        alignment=measured.get('rayAlignment') or {}
        if issue or alignment.get('status')=='unavailable':
            item['cameraCheck']={'issue':issue,'alignment':alignment.get('reason'),
               'meaning':'Recorded exposure only. A later status cannot supply missing geometry for this frame.'}
        items.append(item)
        item['geometryStatus']='image-only'
        if not basis:continue
        try:
            _geometry(state,item,allowed,cfg,paths,basis,cache.get(eid),observer)
            witness=measured.get('decisionRayWitness') or measured.get('staticWorldProjection') or {}
            alignment=witness.get('alignment') or {}
            item['ray'].update({k:alignment.get(k) for k in ('registrationSha256','referenceSha256','lensEpoch')})
        except _RECOVER:
            item['geometryReason']='Exact registered ray or historical scan comparison unavailable on this image.'
    usable=[i for i in items if i.get('geometryStatus')=='registered' and i['recognition'] in _YES]
    for i,a in enumerate([] if individual else usable):
        for b in usable[i+1:]:
            if a['source']==b['source']:continue
            try:pairs.append(_match(state,a,b,records,allowed,cfg,paths,basis))
            except _RECOVER:
                pairs.append(dict(decisionEvidenceIds=[a['boxDecisionId'],b['boxDecisionId']],status='not-comparable'))
    if basis:
        try:current=_basis(state)==basis
        except _RECOVER:current=False
        if not current:
            basis=None;pairs=[]
            for item in items:
                for key in ('surface','ray','alternatives'):item.pop(key,None)
                item.update(geometryStatus='image-only',geometryReason='Map changed during the comparison.')
    structure=_structure(state,basis,cfg) if basis and usable else None
    return dict(schema=1,views=items,comparisons=pairs,unavailable=unavailable,map=basis,structure=structure)


def main():
    import os
    state=Path(os.environ['HOUSEBOT_STATE'])
    allowed=json.loads(os.environ['HOUSEBOT_ALLOWED_SOURCES'])
    args=json.load(sys.stdin)
    result=resolve(state,args['cameras'],args['ids'],allowed,config(),args.get('catalog'),individual=args.get('individual') is True)
    print(json.dumps(result,ensure_ascii=True,allow_nan=False,separators=(',',':')))

if __name__=='__main__':main()
