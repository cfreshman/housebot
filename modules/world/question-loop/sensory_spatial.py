"""Project existing sensor results into immutable, source-scoped reference groups."""
from pathlib import Path
import math
import json

def _point(value):
    return isinstance(value,(tuple,list)) and len(value)==3 and all(type(x)in(float,int) and math.isfinite(x)for x in value)


def spatial_receipt(state,tool,result,allowed_sources,*,db=None):
    import sensory_workspace as ws
    from question_evidence import now,stamp
    state=Path(state)
    safe_tools={'sense_camera','sense_snapshot','sense_world','sense_poses','get_scene','spatial_query','pin_spatial_thing'}
    if tool not in safe_tools or not isinstance(result,dict):raise ValueError('invalid acquisition type')
    if result.get('status') in ('unavailable','error','failed','unresolved','already-placed'):
        raise ValueError('no completed measurement')
    frame='station-display'
    spatial=tool in ('spatial_query','pin_spatial_thing')
    current=ws.digest((state/'calibration/reference-display-transform.json').read_bytes()) if spatial or tool=='get_scene' else None
    transform=result.get('mapTransformSha256') or current
    if transform and transform!=current:raise ValueError('different map revision')
    sources=[];parts=[];times=[];previous=[];observations=[]
    def addsource(name):
        if isinstance(name,str) and name:sources.append(name)
    def at(value):
        if isinstance(value,str):
            try:stamp(value);times.append(value)
            except (ValueError,TypeError):pass
    def add(kind,body,*,geometry=None,label=None,center=None,radius=None,basis=None,source=None,**other):
        fields={'geometryType':geometry,'label':label,'center':center,'radius':radius,'basis':basis,'source':source,**other}
        if geometry:fields.update(coordinateFrame=frame,mapTransformSha256=transform)
        parts.append((kind,body,{k:v for k,v in fields.items()if v is not None}))
    rid=result.get('receiptId') if tool=='spatial_query' else result.get('revisionId') if tool=='pin_spatial_thing' else None
    if not rid:rid=ws._sha(['measured-v1',tool,result])
    at(result.get('asOf'));at(result.get('observedAt'));addsource(result.get('source'))
    for row in result.get('observations')or []:
        if isinstance(row,dict):
            addsource(row.get('source'));at(row.get('observedAt'))
    if tool=='pin_spatial_thing':
        if not db or result.get('status')!='pinned':raise ValueError('stored placement required')
        from contextlib import closing
        with closing(ws.ledger.ro(Path(db))) as conn:
            row=conn.execute("select value_json,valid_from,recorded_at from assertion where id=? and semantics='named-spatial-pin'",(rid,)).fetchone()
            if not row:raise ValueError('unknown placement')
            val=json.loads(row[0])
            if val.get('mapTransformSha256')!=current:raise ValueError('different map revision')
            g=val['geometry']
            for v in g.get('views',[]):addsource(v.get('source'));at(v.get('observedAt'))
            at(ws.ledger.iso(row[1]))
            for ref in val.get('decisionEvidenceIds',[]):previous.append(ref)
            if g.get('sourceGeometryId'):previous.append(g['sourceGeometryId'])
            add('placement',dict(placementRevisionId=rid,geometryReceiptId=result.get('geometryReceiptId')),
                geometry='sphere3d' if g.get('radius')is not None else 'point3d',center=g['centerXYZ'],
                radius=g.get('radius'),basis=g['uncertainty'])
    elif tool=='spatial_query':
        ray=result.get('rayEvidence')or{}
        for r in [ray,(result.get('corroboration')or{}).get('evidence')or{}]:
            if not r:continue
            view=r.get('camera')or{}
            addsource(r['source']);at(view.get('observedAt'))
            for key in ('geometryId','decisionEvidenceId'):
                if view.get(key):previous.append(view[key])
            add('ray',{'ray':r},geometry='cone3d'if r.get('halfAngleDegrees')else 'ray3d',
                source=r['source'],basis='A calibrated direction. No target depth assigned.',
                origin=r['originXYZ'],direction=r['centerDirectionXYZ'],observed_at=view.get('observedAt'))
        if _point(result.get('point')):
            add('point',dict(geometryReceiptId=rid,operation=result['operation'],triangleIndex=result.get('triangleIndex')),
                geometry='point3d',center=result['point'],basis=result.get('description')or'Conditional estimate')
        for t in result.get('candidates')or[]:
            if _point(t.get('point')):
                add('search-region',dict(geometryReceiptId=rid,candidateId=t.get('id')),geometry='sphere3d',
                    center=t['point'],radius=t.get('radius'),basis='Search hypothesis only.')
        for t in result.get('anchors')or[]:
            identity=t.get('id')or''
            cam=identity[7:] if identity.startswith('camera:') else None
            if cam:addsource(cam)
            if _point(t.get('xyz')):
                add('anchor',dict(anchorId=identity),source=cam,geometry='camera3d'if cam else 'point3d',
                    center=t['xyz'],label=t.get('name'),basis=t.get('status'))
        if result.get('operation')=='compare_boxes':
            for v in result['observations']:previous.append(v['decisionEvidenceId'])
            body=dict(basis=result.get('basis'),predictedBoxes=result.get('predictedBoxes'))
            world=result.get('commonPoint')
            if result.get('recognitionBasis'):
                body.update(recognitionBasis=result['recognitionBasis'],observations=result['observations'])
                for row in result['observations']:
                    linked=(row.get('recognition')or{}).get('decisionEvidenceId')
                    if linked:previous.append(linked)
            if world:
                body.update(commonPoint=world,observations=result['observations'])
            add('comparison',body,basis=result.get('basis'))
            if world and world.get('status')=='conditional-outer-bound':
                target=world.get('searchRegion')or{}
                if world.get('mapTransformSha256')!=current:raise ValueError('common region map changed')
                if _point(target.get('point')) and target.get('radius',0)>0:
                    add('search-region',dict(geometryReceiptId=rid,decisionEvidenceIds=[v['decisionEvidenceId']for v in result['observations']],
                            bounds=world['withSearchMargins']),geometry='sphere3d',
                        center=target['point'],radius=target['radius'],basis=world['meaning'])
    else:
        geometry=result.get('geometry')or{}
        for cam in result.get('cameras')or[]:
            if not isinstance(cam,dict)or cam.get('id') not in allowed_sources:continue
            addsource(cam['id']);at((cam.get('motion')or{}).get('observedAt'))
            if _point(cam.get('position')):
                add('camera',dict(orientationCameraToRoomXYZW=cam.get('orientationCameraToRoomXYZW'),
                    calibration=cam.get('calibratedRegistration')),geometry='camera3d',source=cam['id'],
                    center=cam['position'],basis=cam.get('status')or'Camera estimate at scene read')
        if geometry.get('coordinateFrame')==frame and geometry.get('floorPolygon'):
            add('map',dict(geometry=geometry),geometry='polygon3d',label='Measured floor and structural outline',
                basis=geometry.get('status'),units=geometry.get('units'))
        for obj in result.get('mappedObjects')or[]:
            if _point(obj.get('anchor')):
                add('landmark',dict(mapAnchorId=obj.get('id'),outline=obj.get('outline')),geometry='bounds3d',
                    label=obj.get('label'),center=obj['anchor'],basis=obj.get('status'),bounds=obj.get('bounds'))
        from sensor_sources import extract
        declared,stamps=extract(result)
        for name in declared:addsource(name)
        for when in stamps:at(when)
        if tool in ('sense_poses','sense_snapshot','sense_world','sense_camera')or not parts:
            add('pose' if tool=='sense_poses'else 'sensor-status',
                dict(measurements=result),basis='Authorized sensor output. Tracking labels do not identify a person.')
    if not parts:
        add('geometry-result',dict(result=result),basis=str(result.get('operation')or tool))
    sources=list(dict.fromkeys(sources))
    ws._scope(sources,allowed_sources)
    if not times:times=[now()]
    times.sort(key=stamp)
    request=ws.envelope(tool,rid,sources,times[-1],interval=dict(startAt=times[0],endAt=times[-1]))
    with ws.connection(state,True) as c:
        prior=c.execute('select id from requests where id=?',(rid,)).fetchone()
        if prior:return ws._request(c,rid,allowed_sources)
        origins=[]
        for original in previous:
            try:origins.append(ws._artifact(c,original,allowed_sources)['artifactId'])
            except ValueError:continue
        for i,(kind,body,fields) in enumerate(parts):
            item=ws.add(c,request,kind,i,body,parents=origins,**fields)
            request['observations'].append(ws.compact(item));request['evidenceIds'].extend(item['evidenceIds'])
        return ws.finish(c,request,'Derived sensor geometry or observations. No entity identification or physical origin is inferred.')
