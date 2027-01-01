"""Resolve a selected mask from original geometry with no camera or inference."""
from best_position_object import _basis,_structure,_direction_spread,_RECOVER,config
from placement_options import _candidate
from sensory_geometry import resolve_geometry

def resolve(state,requested,identity,allowed,cfg):
    permitted=set(allowed)
    if not requested or not set(requested)<=permitted:raise ValueError('camera outside grant')
    paths=[str(x['evidenceDb'])for x in (cfg,*cfg.get('backends',{}).values()) if x.get('evidenceDb')]
    source=resolve_geometry(state,identity,permitted,paths)
    if source['item']['kind']!='mask':raise ValueError('a source mask is required')
    item=source['item']
    if item['source'] not in requested:raise ValueError('mask outside camera selection')
    ray=source['ray'];frame=_basis(state)
    if ray['mapTransformSha256']!=frame['mapTransformSha256']:raise ValueError('map changed')
    observer=None
    if cfg.get('scanMesh'):
        try:
            from scan_observer import observation_index
            observer=observation_index(state,cfg['scanMesh'])
        except _RECOVER:pass
    choices=_candidate(state,ray,cfg,frame,identity,context=source,observer=observer,allowed=permitted)
    measurement=source['measurement']
    x,y=measurement['interiorPoint'];w,h=measurement['parentSize']
    direction=[x/w,y/h]
    try:spread=_direction_spread(state,ray,direction)
    except _RECOVER:spread=None
    opts=[]
    for row in choices.get('options',[]):
        if row.get('arguments',{}).get('geometryId')!=identity:raise ValueError('wrong region')
        opts.append({k:v for k,v in row.items()if k!='arguments'})
    selected=dict(source=item['source'],observedAt=item['observedAt'],geometryId=identity,
        senseRequestId=item['senseRequestId'],geometryType='mask2d',parentPixelBounds=measurement['bounds'],
        parentSize=measurement['parentSize'],interiorPoint=measurement['interiorPoint'],areaPixels=measurement['area'],
        label=item.get('label'),detectorScore=item.get('confidence'),evidenceIds=item['evidenceIds'],
        geometryStatus='registered',recognition='unassessed',choiceInputs=[],alternatives=opts,
        ray=dict(originXYZ=ray['originXYZ'],directionXYZ=ray['centerDirectionXYZ'],parentUV=direction,
                 rayEvidenceSha256=ray['rayEvidenceSha256'],centerSensitivityPerUnit=spread))
    for m in opts:
        if m.get('method')=='scan-surface':
            selected['surface']=dict(status='hit',point=m['centerXYZ'],firstFace=m.get('firstFace'))
    structure=_structure(state,frame,cfg)
    if _basis(state)!=frame:raise ValueError('map changed')
    return dict(schema=1,views=[selected],map=frame,structure=structure,comparisons=[],
                unavailable=choices.get('unavailable',{}),sources=sorted(permitted.intersection(item['sources'])))

if __name__=='__main__':
    import os,sys,json
    from pathlib import Path
    args=json.load(sys.stdin)
    if set(args)!={'geometryId','cameras'}:raise ValueError('choose a mask and its cameras')
    report=resolve(Path(os.environ['HOUSEBOT_STATE']),args['cameras'],args['geometryId'],
                   json.loads(os.environ['HOUSEBOT_ALLOWED_SOURCES']),config())
    print(json.dumps(report,ensure_ascii=True,allow_nan=False))
