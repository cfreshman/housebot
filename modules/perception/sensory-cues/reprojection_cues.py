"""Optional changed-camera review. Read-only, no selection by label or synthetic imagery.

A candidate is a geometric conflict under the *conditional* interpretation that
both recorded image areas could contain the same stationary mapped feature.
No assertion of identity, physical movement, current visibility, or replacement.
"""
from collections import defaultdict
from itertools import groupby
from pathlib import Path
import json

import numpy as np

import knowledge_ledger as k
from claim_corrections import active_clause
from placement_receipt import visible_prior
from spatial_query import map_transform
from spatial_query_dispatch import load_receipt
from spatial_ray_search import decision_record,decision_ray
from scan_raycast import scan_frame
from landmark_projection import _verified_landmarks,_reference_cameras,_plane_sides,_inside
from rectangle_bounds import _profile,_bearing_box
from camera_lens import project_display
from world_region import broad_outer,calibration_padding

FEATURE='changed-camera-projection'
BAD=(ValueError,TypeError,KeyError,IndexError,ArithmeticError,FileNotFoundError,AttributeError)


def _refs(c,row,at,known):
    refs=list(map(dict,c.execute("""SELECT e.id,e.source_id,e.source_kind,e.receipt_sha,e.observed_at,e.recorded_at
        FROM assertion_evidence x JOIN evidence e ON e.id=x.evidence_id
        WHERE x.assertion_id=? ORDER BY e.id""",(row['id'],))))
    if not refs or any(e['recorded_at']>known or e['observed_at']>at for e in refs):
        raise ValueError('incomplete reference visibility')
    row['refs']=refs
    return refs


def _heads(c,at,known):
    """Enter via indexed evidence kinds. Include later revisions of every type."""
    live,params=active_clause(c,known)
    sql=f"""SELECT DISTINCT a.id,a.entity_id,a.valid_from,a.recorded_at,a.semantics,a.value_json
        FROM evidence e INDEXED BY evidence_observed
        CROSS JOIN assertion_evidence x ON x.evidence_id=e.id CROSS JOIN assertion a ON a.id=x.assertion_id
        WHERE e.source_kind IN ('spatial-geometry-receipt','world-map-snapshot')
        AND e.observed_at<=? AND e.recorded_at<=? AND a.valid_from<=? AND a.recorded_at<=? AND {live}
        AND ((a.semantics='named-spatial-pin' AND json_extract(a.value_json,'$.geometry.type')='historical-scan-surface-point')
        OR (a.predicate='measured-map-anchor' AND a.status='supported'))"""
    rows=[dict(r) for r in c.execute(sql,(at,known,at,known,*params))]
    if not rows:return [],{}
    # A later search sphere can supersede a scan hit even though the sphere
    # need not carry its own spatial-geometry receipt.
    successors=[dict(r) for r in c.execute(f"""SELECT a.id FROM relation rel
        JOIN assertion a ON a.id=rel.source_id WHERE rel.kind='revises-spatial-pin'
        AND rel.target_id IN (SELECT value FROM json_each(?)) AND a.semantics='named-spatial-pin'
        AND a.valid_from<=? AND a.recorded_at<=? AND {live}""",
        (k.enc([a['id'] for a in rows]),at,known,*params))]
    retired=visible_prior(c,rows+successors,known)
    pins=[];anchors={}
    for a in sorted(rows,key=lambda r:(r['valid_from'],r['recorded_at'],r['id'])):
        if a['id'] in retired:continue
        try:
            refs=_refs(c,a,at,known)
            a['value']=json.loads(a.pop('value_json'))
            if a['semantics']=='named-spatial-pin':
                pins.append(a)
            elif all(e['source_kind']=='world-map-snapshot' and e['source_id']==a['entity_id'] for e in refs):
                anchors[a['entity_id']]=a
        except BAD:continue
    return pins,anchors


def _boxes(c,after,at,known):
    live,params=active_clause(c,known)
    # Latest eligible witness first. No LIMIT or arbitrary temporal lookback.
    return c.execute(f"""SELECT a.id,a.valid_from,a.recorded_at,e.observed_at,
         json_extract(e.metadata,'$.source') AS src,
         json_extract(e.metadata,'$.boxMeasurement.parentPixelBounds') AS pixels,
         coalesce(json_extract(e.metadata,'$.region.parentSize[0]'),json_extract(e.metadata,'$.width')) AS width,
         coalesce(json_extract(e.metadata,'$.region.parentSize[1]'),json_extract(e.metadata,'$.height')) AS height,
         coalesce(json_extract(e.metadata,'$.decisionRayWitness.alignment.registrationSha256'),
                  json_extract(e.metadata,'$.staticWorldProjection.alignment.registrationSha256')) AS pose
      FROM evidence e INDEXED BY evidence_observed
      CROSS JOIN assertion_evidence x ON x.evidence_id=e.id CROSS JOIN assertion a ON a.id=x.assertion_id
      WHERE e.source_kind='decision_evidence' AND e.observed_at>? AND e.observed_at<=? AND e.recorded_at<=?
        AND json_extract(e.metadata,'$.question.type')='box'
        AND a.semantics='frame-hypothesis' AND a.valid_from<=? AND a.recorded_at<=? AND {live}
      ORDER BY e.observed_at DESC""",(after,at,known,at,known,*params))


def _native(ref,state,allowed,dbs,at,known):
    # Hash both the immutable native receipt and its ledger projection. Use
    # the canonical resolver for selected-image, crop, frame and optics checks.
    ident=ref['source_id']
    doc=decision_record(ident,dbs)
    if doc['answer']['type']!='box' or k.digest(doc)!=ref['receipt_sha'] or k.stamp(doc['receivedAt'])>known:
        raise ValueError('unmatched native Box')
    frame=doc['frame']
    sources={v['source'] for v in (frame.get('views') or [frame])}
    sources.update(frame.get('sources') or [])
    sources.update((frame.get('referenceInputs') or {}).get('sources') or [])
    if frame.get('audioCoverage'):sources.add(frame['audioCoverage']['source'])
    if not sources or not sources<=allowed:raise ValueError('unauthorized presentation')
    r=decision_ray(state,ident,None,allowed,dbs)
    when=k.stamp(r['camera']['observedAt'])
    if when>at or when!=ref['observed_at']:raise ValueError('sample time mismatch')
    return r,sources


def _saved(pin,state,mesh,frame_hash,th):
    g=pin['value']['geometry']
    if pin['value']['mapTransformSha256']!=th or g['scanMeshSha256']!=mesh['sha256'] or g['meshToStationSha256']!=frame_hash:
        raise ValueError('map mismatch')
    refs={r['source_kind']:r for r in pin['refs']}
    if len(refs)!=len(pin['refs']) or len(refs)!=2:raise ValueError('ambiguous pin proof')
    ref=refs['spatial-geometry-receipt']
    saved=load_receipt(state,ref['source_id'])
    if (saved['operation']!='raycast_scan' or saved['status']!='hit' or k.digest(saved)!=ref['receipt_sha']
            or saved['point']!=g['centerXYZ'] or g['views']!=[saved['rayEvidence']['camera']]
            or saved['mapTransformSha256']!=th
            or any(saved[key]!=g[key] for key in ('scanMeshSha256','meshToStationSha256','triangleIndex'))):
        raise ValueError('pin/scan mismatch')
    return saved['rayEvidence'],refs


def _prior(pin,original,refs,state,allowed,dbs,at,known):
    g=pin['value']['geometry']
    if 'decision_evidence' in refs:
        r,sources=_native(refs['decision_evidence'],state,allowed,dbs,at,known)
    else:
        from sensory_geometry import resolve_geometry
        ref=refs['sensory-artifact']
        if ref['id']!=g['maskEvidenceId'] or ref['source_id']!=g['sourceGeometryId']:
            raise ValueError('unmatched mask evidence')
        ctx=resolve_geometry(state,ref['source_id'],allowed,dbs)
        item=ctx['item']
        if (item['kind']!='mask' or k.stamp(item['recordedAt'])>known or k.stamp(item['observedAt'])>at
                or ref['id'] not in item['evidenceIds']
                or k.digest({i:v for i,v in item.items() if i!='evidenceIds'})!=ref['receipt_sha']):
            raise ValueError('unmatched mask artifact')
        r,sources=ctx['ray'],set(item['sources'])
    if original!=r:raise ValueError('pin ray mismatch')
    return r,sources


def _point(r,reg,B,xyz):
    # Cover every modeled pixel branch for the archived broad lens.
    p=np.asarray(xyz,float)
    uv,ok=project_display([p],reg,B)
    q=(p-reg['position_display'])@B.T@np.asarray(reg['R_world_to_camera']).T
    choices=np.vstack([uv[ok],broad_outer(q[None,:],reg)])
    if not len(choices):return
    size=np.array([r['camera']['width'],r['camera']['height']])
    lo,hi=np.asarray(r['region']).reshape(2,2)
    pad=calibration_padding(reg.get('p90_reprojection_px'))
    gap=np.maximum(0,np.maximum(lo-choices,choices-hi))
    return dict(pixels=(choices*size).tolist(),outsidePx=float(np.linalg.norm(gap*size,axis=1).min()),
                remainingPx=float(np.linalg.norm(np.maximum(0,gap-pad)*size,axis=1).min()),
                marginPx=(pad*size).tolist())


def _covers(reg,r,B,obj,coordinate,poses,pose_hash,verified):
    # Use the original contour in ideal tangent coordinates. Never compare
    # raw image edges as straight lines under the distorted lens.
    C=np.array(r['originXYZ'])
    R=B.T@np.asarray(reg['R_world_to_camera']).T
    q=(np.asarray(obj['outline'])-C)@R
    d=np.asarray(r['centerDirectionXYZ'])@R
    if not (q[:,2]>0).all() or d[2]<=0 or not _inside(d[:2]/d[2],q[:,:2]/q[:,2:]):return
    side=_plane_sides(obj,[C],poses,pose_hash) or {}
    if side.get('relativeToReferenceCameras')!=['same-side']:return
    alt=_point(r,reg,B,coordinate)
    if not alt or alt['outsidePx']!=0:return
    if r['rayEvidenceSha256'] not in verified:
        _bearing_box(r,reg,True)  # Verify model support for the entire padded rectangle.
        verified.add(r['rayEvidenceSha256'])
    return alt


def _candidate(row,coordinate,known_pixels):
    # Only skip when a previously verified identical optical pose has a
    # projection wholly outside the inclusive measured pixel envelope.
    # This is a negative optimization only. No cue can use a preview as proof.
    if not (row['pixels'] and row['width'] and row['height']):return True
    recon=known_pixels.get((row['src'],row['pose'],tuple(coordinate)))
    if recon is None:return True
    try:
        lo,hi=np.array(json.loads(row['pixels']),float).reshape(2,2)
        xy=recon*[row['width'],row['height']]
    except BAD:return True
    return bool(np.any(np.all((xy>=lo)&(xy<=hi),axis=1)))


def _cue(group,later,r,sources,miss,alternate,world):
    pin,anchor,old,_,prior_sources=group
    ids=[pin['id'],anchor['id'],later['id']]
    refs={e['id']:e for a in (pin,anchor,later) for e in a['refs']}
    earlier,now=old['camera'],r['camera']
    obs=now['observedAt']
    size=[now['width'],now['height']]
    facts=dict(assertionIds=ids,source=now['source'],mapTransformSha256=world['map'],
        structureSha256=world['structure'],referencePoseSha256=world['pose'],
        originalGeometryRevision=pin['id'],laterBoxDecisionId=now['decisionEvidenceId'],
        alternateMapEntity=anchor['entity_id'],alternateMapAssertion=anchor['id'],
        priorObservationAt=earlier['observedAt'],registrations=[earlier['registrationSha256'],now['registrationSha256']],
        originSeparation=float(np.linalg.norm(np.subtract(old['originXYZ'],r['originXYZ']))),
        units=world['units'],parentSize=size,laterBoxParentPixels=(np.array(r['region'])*np.tile(size,2)).tolist(),
        earlierPointInLaterView=miss,measuredOutlineCenterInLaterView=alternate['pixels'])
    # One version chain per active pin and alternate. A new Box may replace
    # the supporting references without spawning parallel alerts.
    ident=k.digest([FEATURE,world['map'],pin['id'],anchor['id']])
    recorded=max([a['recorded_at'] for a in (pin,anchor,later)]+[e['recorded_at'] for e in refs.values()])
    return dict(id=ident,revision=k.digest([ident,facts,sorted(refs)]),category='coherence',
        kind=FEATURE,status='active',subjectIds=[pin['entity_id'],anchor['entity_id']],
        sources=sorted(sources|prior_sources),evidenceIds=sorted(refs),basis=facts,
        observedAt=obs,recordedAt=k.iso(recorded),
        summary='After a change of camera position, the earlier pin projects %.1f pixels outside '
                'a later box. A measured outline center fits both views.'%miss['outsidePx'],
        uncertainty='Assumes both regions refer to the same stationary feature. The margin is a search '
                    'heuristic. Motion, different subjects and incomplete views remain possible.',
        actions=[dict(tool='get_knowledge',args=dict(kind='assertion',assertionId=i)) for i in ids])


def _scan(c,state,scope,dbs,mesh,at,known,expected_map,stats):
    pins,anchors=_heads(c,at,known)
    if not pins or not anchors:return []
    tr,B,th=map_transform(state)
    if expected_map is not None and th!=expected_map:return []
    _,fh=scan_frame(state,mesh,th)
    scene,sh=_verified_landmarks(state,mesh,th)
    poses,ph=_reference_cameras(state,mesh,th,sh)
    if not poses:return []
    world=dict(map=th,structure=sh,pose=ph,units=tr['units'])
    landmarks=[]
    for obj in scene.get('objects',[]):
        anchor=anchors.get(obj.get('id'))
        if not anchor or not obj.get('outline') or obj.get('coordinateFrame')!='station-display':continue
        if obj.get('status')!='verified-planar-candidate':continue
        # The measured outline centroid must come from the same authenticated
        # mesh-to-Station structure as the active scan point.
        # Same arithmetic order as zone_world.map_objects. No configurable
        # distance cutoff or image similarity threshold.
        centroid=[sum(v[j] for v in obj['outline'])/len(obj['outline']) for j in range(3)]
        if anchor['value']['xyz']!=centroid:continue
        landmarks.append((anchor,obj))
    if not landmarks:return []
    pending={};verified=set();known_pixels={}
    for pin in pins:
        try:
            if pin['value']['geometry']['views'][0]['source'] not in scope:continue
            old,refs=_saved(pin,state,mesh,fh,th)
            reg=_profile(state,old,th,B)
            for anchor,obj in landmarks:
                if _covers(reg,old,B,obj,anchor['value']['xyz'],poses,ph,verified):
                    old,inputs=_prior(pin,old,refs,state,scope,dbs,at,known)
                    initial=_point(old,reg,B,pin['value']['geometry']['centerXYZ'])
                    if not initial or initial['outsidePx']!=0:continue
                    pending[(pin['id'],anchor['id'])]=(pin,anchor,old,obj,inputs)
        except BAD:continue
    stats['outlineCandidates']=len(pending)
    if not pending:return []
    after=min(k.stamp(t[2]['camera']['observedAt']) for t in pending.values())
    out=[]
    # Newest *comparable* registration wins for each pin-outline pair. An
    # equally recent box covering both older hypotheses cancels that conflict.
    for when,group in groupby(_boxes(c,after,at,known),key=lambda row:row['observed_at']):
        decisions=defaultdict(list)
        for row in group:
            stats['boxMetadataRows']+=1
            possible=[(i,item) for i,item in pending.items()
                if row['src']==item[2]['source'] and row['pose']!=item[2]['camera']['registrationSha256']
                and when>k.stamp(item[2]['camera']['observedAt'])
                and _candidate(row,item[1]['value']['xyz'],known_pixels)]
            if not possible:continue
            later=dict(row)
            try:
                refs=_refs(c,later,at,known)
                if len(refs)!=1 or refs[0]['source_kind']!='decision_evidence':continue
                stats['verifiedBoxAttempts']+=1
                r,inputs=_native(refs[0],state,scope,dbs,at,known)
                reg=_profile(state,r,th,B)
                for key,item in possible:
                    pin,anchor,old,obj,_=item
                    oldcam,newcam=old['camera'],r['camera']
                    if (r['source']!=old['source'] or oldcam['frameSha256']==newcam['frameSha256']
                            or oldcam['registrationSha256']==newcam['registrationSha256']
                            or old['originXYZ']==r['originXYZ']):continue
                    coordinate=anchor['value']['xyz']
                    lookup=(r['source'],newcam['registrationSha256'],tuple(coordinate))
                    if lookup not in known_pixels:
                        projected=_point(r,reg,B,coordinate)
                        if projected:
                            known_pixels[lookup]=np.array(projected['pixels'])/[newcam['width'],newcam['height']]
                    alt=_covers(reg,r,B,obj,coordinate,poses,ph,verified)
                    if not alt:continue
                    miss=_point(r,reg,B,pin['value']['geometry']['centerXYZ'])
                    if miss is None:continue
                    decisions[key].append(_cue(item,later,r,inputs,miss,alt,world) if miss['remainingPx']>0 else None)
            except BAD:continue
        for key,answers in decisions.items():
            pending.pop(key)
            if all(answers):out.append(min(answers,key=lambda a:a['revision']))
        if not pending:break
    if map_transform(state)[2]!=th:raise RuntimeError('registration frame changed during projection review')
    return sorted(out,key=lambda a:a['id'])


def review(c,state,*,asof,known_at,allowed_sources,decision_dbs,mesh,expected_map=None,stats=None):
    """Return active read-only candidates for runner.render. The caller owns authorization.

    Uses an existing SQLite row-factory transaction when supplied. Never starts
    a service, persists an observation, or creates a text review job.
    """
    if not allowed_sources or not mesh or not decision_dbs:return []
    if stats is None:stats={}
    stats.update(outlineCandidates=0,boxMetadataRows=0,verifiedBoxAttempts=0)
    own=not c.in_transaction
    if own:c.execute('BEGIN')
    try:
        return _scan(c,Path(state),set(allowed_sources),decision_dbs,mesh,k.stamp(asof),
                     k.stamp(known_at),expected_map,stats)
    except BAD:
        return []
    finally:
        if own:c.rollback()

