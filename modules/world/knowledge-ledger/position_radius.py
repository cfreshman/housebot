"""An agent's positional tolerance, separate from extent and search geometry."""
import hashlib
import json
import math
from pathlib import Path


def _valid(n):
    return type(n) in (float,int) and math.isfinite(n) and n>0


def _pose_scale(state,transform,known_at=None):
    # A legacy aggregate has no intrinsic map ID. An explicit crosswalk
    # binds *both* input hashes. Never use a trial from another reconstruction.
    import datetime as dt
    p=Path(__file__).parent/'scale-evidence'/(transform+'.json')
    if not p.is_file():return None
    try:
        ref=json.loads(p.read_bytes())
        if ref.get('schema')!=1 or ref.get('mapTransformSha256')!=transform or ref.get('method')!='paired-pose-scale':return None
        date=dt.datetime.fromisoformat(ref['registeredAt']).timestamp()
        if known_at is not None and date>known_at:return None
        raw=(Path(state)/'calibration'/'automatic-body-scale-experiment.json').read_bytes()
        if hashlib.sha256(raw).hexdigest()!=ref['sourceSha256']:return None
        # learn_body_scale.py reports map length divided by estimated
        # body-model length in meters. Conversion to meters is its reciprocal.
        row=json.loads(raw)['results'][0]
        mid=row['scaleMedian'];low,high=row['scaleIqr']
        left=row['firstHalfScale'];right=row['secondHalfScale']
        if not all(_valid(x) for x in (mid,low,high,left,right,row['scaleSamples'],row['pairFrames'])):return None
        if not (low<=mid<=high):return None
        return dict(status='estimated',metersPerMapUnit=1/mid,feetPerMapUnit=1/mid/0.3048,
            sourceSha256=ref['sourceSha256'],registeredAt=ref['registeredAt'],
            basis='Two-view landmark distances compared with model-estimated body segments in meters. Receiver times only. Approximate scale with possible shared model bias.',
            sampleIqrMetersPerMapUnit=[1/high,1/low],splitHalfMetersPerMapUnit=[1/left,1/right],
            pairFrames=row['pairFrames'],segmentSamples=row['scaleSamples'])
    except (OSError,KeyError,TypeError,ValueError,IndexError,ArithmeticError):
        return None


def scale_info(state,transform,known_at=None):
    path=Path(state)/'calibration'/'reference-display-transform.json'
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=transform:raise ValueError('map changed while reading distance units')
    info=json.loads(raw)
    unit=str(info.get('units','')).strip().lower()
    if unit in {'m','meters','metres','meter','metre'}:scale=1.0
    elif unit in {'ft','feet','foot'}:scale=0.3048
    elif info.get('scaleVerified')is True and _valid(info.get('metersPerUnit')):scale=float(info['metersPerUnit'])
    else:return _pose_scale(state,transform,known_at)
    return dict(status='declared' if unit in {'m','meters','metres','meter','metre','ft','feet','foot'}else 'verified',
                metersPerMapUnit=scale,feetPerMapUnit=scale/0.3048,basis='Native map unit or verified scale on the map transform.')


def scale_fields(state,transform,known_at=None):
    info=scale_info(state,transform,known_at)
    return {'scale':info,'metersPerMapUnit':info['metersPerMapUnit']} if info else {'metersPerMapUnit':None}


def metric_scale(state,transform):
    return scale_fields(state,transform)['metersPerMapUnit']


def description(meters):
    if meters==0:return '0 m (0 ft)'
    metric=f'{meters*100:.2g} cm' if meters<1 else f'{meters:.2g} m'
    return f'about {metric} ({meters/0.3048:.2g} ft)'


def distance_units(d,scale):
    if not scale:return {'map':d}
    return {'map':d,'meters':d*scale['metersPerMapUnit'],'feet':d*scale['feetPerMapUnit'],'scaleStatus':scale['status'],'description':description(d*scale['metersPerMapUnit'])}


def to_map(d,unit,scale):
    if type(d)not in(float,int)or not math.isfinite(d)or d<0:raise ValueError('invalid position radius')
    if unit=='map':return float(d)
    if unit not in ('ft','m'):raise ValueError('unknown radius unit')
    if not scale:return None
    r=d*(0.3048 if unit=='ft'else 1)/scale['metersPerMapUnit']
    if not math.isfinite(r):raise ValueError('invalid position radius')
    return r


def attachment(state,basis,args):
    if 'radius'not in args:
        if 'radiusUnit'in args or 'radiusBasis'in args:raise ValueError('position radius required')
        return None
    value=args['radius'];unit=args.get('radiusUnit','map')
    if type(value)not in(int,float)or not math.isfinite(value) or value<0:raise ValueError('invalid position radius')
    if unit not in ('map','m','ft'):raise ValueError('unknown radius unit')
    reason=args.get('radiusBasis','Agent estimate')
    if not isinstance(reason,str)or not reason.strip():raise ValueError('invalid position radius basis')
    info=scale_info(state,basis['mapTransformSha256'])
    scale=info and info['metersPerMapUnit']
    r=to_map(value,unit,info)
    out={'radius':value,'unit':unit,'mapRadius':r,'basis':reason.strip(),
         'meaning':'Estimated distance from the proposed point. No calibrated probability or object size is implied.'}
    if scale is not None:
        meters=r*scale
        if not math.isfinite(meters/0.3048):raise ValueError('invalid position radius')
        out.update(metersPerMapUnit=scale,meters=meters,feet=meters/0.3048,scaleStatus=info['status'],description=description(meters))
        if info['status']=='estimated':
            out.update(scaleSourceSha256=info['sourceSha256'],scaleBasis=info['basis'])
    elif unit!='map':
        out['conversion']='Physical radius retained as stated. Map scale is unverified, so no numerical map radius was inferred.'
    return out
