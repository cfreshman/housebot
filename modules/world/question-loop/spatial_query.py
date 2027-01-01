"""Camera-agnostic spatial queries over exact calibrated receipts, no model/capture."""
import argparse,hashlib,json,math,time
from pathlib import Path
import numpy as np
from world_region import read,optional,sha,stamp,unit_rays,broad_outer,camera_points_to_uv,project_display,alternate
from world_region_alignment import verify_static_alignment
from world_region import calibration_padding
from question_evidence import read_frame

def vec(v,n):
    x=np.asarray(v,float)
    if x.shape!=(n,) or not np.isfinite(x).all():raise ValueError('finite vector required')
    return x

def map_transform(state):
    # The camera registry and pose tracks are unrelated to a retained optical binding.
    raw=(Path(state)/'calibration/reference-display-transform.json').read_bytes()
    tr=json.loads(raw.decode('utf-8-sig'))
    B=np.asarray(tr['basis'],float)
    if B.shape!=(3,3) or not np.allclose(B@B.T,np.eye(3),atol=.001):raise ValueError('invalid map basis')
    return tr,B,hashlib.sha256(raw).hexdigest()

def map_data(state):
    return read(state/'station-room.json'),*map_transform(state)

def view(state,source):
    room,tr,B,th=map_data(state)
    if source not in [x.get('id') for x in room['cameras']]:raise ValueError('unknown camera')
    p=state/'calibration'/f'{source}-registration.json'
    reg_bytes=p.read_bytes();reg=json.loads(reg_bytes.decode('utf-8-sig'));rh=hashlib.sha256(reg_bytes).hexdigest()
    from enrolled_view import fixed,authority
    lens=reg.get('lensCalibration',{});external=fixed(state,source,reg)
    epoch=None if external else read(state/f'camera-lens-epoch-{source}.json')
    a=read(state/'camera-calibration-status.json'); s=a.get('sources',{}).get(source,{})
    now=time.time()
    if external:
        if not authority(state,source,reg_bytes,th,now=now):raise ValueError('current fixed optics not verified')
    elif not (a.get('authority')=='independent-camera-registration' and s.get('validCameraGeometry') is True and s.get('state')=='registered' and s.get('registrationSha256')==rh and s.get('registrationGeneration')==reg.get('registeredAt') and s.get('lensEpoch')==epoch.get('epoch')==lens.get('epoch') and lens.get('validated') is True and epoch.get('phase')=='settled' and epoch.get('requestedMode')==lens.get('requestedMode') and epoch.get('readbackMode')==lens.get('reportedMode') and all(-.5<=now-stamp(k)<=3.5 for k in (s['observedAt'],a['updatedAt']))):raise ValueError('current camera registration not verified')
    frame,raw=read_frame(source,state)
    proof=verify_static_alignment(state,{'source':source,'registrationSha256':rh,'registrationGeneration':reg['registeredAt'],'lensEpoch':lens['epoch']},frame,raw,preserve_for_map=th)
    if not proof['verifiedSameView']:raise ValueError('exact current frame did not match verified registration')
    if sha(state/'calibration/reference-display-transform.json')!=th:raise ValueError('map changed')
    camera={'source':source,'observedAt':frame['observedAt'],'frameSha256':frame['sha256'],'width':frame['width'],'height':frame['height'],'registrationSha256':rh,'registrationGeneration':reg['registeredAt'],'lensEpoch':lens['epoch'],'requestedMode':lens.get('requestedMode'),'reportedMode':lens.get('reportedMode'),'alignment':proof['sameViewEvidence'],'calibrationP90NativePx':reg.get('p90_reprojection_px')}
    if 'registrationHistory' in proof:camera['registrationHistory']=proof['registrationHistory']
    return room,tr,B,th,reg,camera

def rays(uv,reg,B):
    q,good=unit_rays(uv,reg)
    return q@np.asarray(reg['R_world_to_camera'])@B,good

def inside_polygon(x,z,p):
    hit=False
    for a,b in zip(p,np.roll(p,-1,axis=0)):
        if (a[2]>z)!=(b[2]>z) and x<(b[0]-a[0])*(z-a[2])/(b[2]-a[2])+a[0]:hit=not hit
    return hit

def crop(state,source,region):
    r=vec(region,4)
    if not (np.all(r>=0) and np.all(r<=1) and np.all(r[2:]>r[:2])):raise ValueError('ordered normalized image crop required')
    room,tr,B,th,reg,receipt=view(state,source); C=np.asarray(reg['position_display'],float)
    # Samples span even distorted perimeter and interior; not a four-corner pinhole approximation.
    grid=np.stack(np.meshgrid(np.linspace(r[0],r[2],17),np.linspace(r[1],r[3],17)),axis=-1).reshape(-1,2)
    d,good=rays(grid,reg,B); idx=np.flatnonzero(good)
    if not len(idx):raise ValueError('crop outside verified lens support')
    middle=np.array([(r[:2]+r[2:])*.5]); center,centerOk=rays(middle,reg,B)
    # Use forward projection + exact inverse ray consistency. Nonmonotone SuperView
    # side branch handled explicitly by direct per-map-point inverse-consistent footprint.
    P=np.asarray(room['room']['points'],float)
    q=(P-C)@B.T@np.asarray(reg['R_world_to_camera']).T
    uv,valid=camera_points_to_uv(q,reg)
    pad=calibration_padding(reg.get('p90_reprojection_px'),reg)
    hit=valid&((uv>=r[:2]-pad)&(uv<=r[2:]+pad)).all(1)
    if not alternate(reg) and float(reg.get('stretch',0))>1/3:
        # Outer branch candidates need source-point association, not the bulk helper's flattened output.
        for i in np.flatnonzero((~hit)&(q[:,2]>.06)):
            u=broad_outer(q[i:i+1],reg)
            if len(u) and np.any(((u>=r[:2]-pad)&(u<=r[2:]+pad)).all(1)):hit[i]=True
    ids=np.flatnonzero(hit); distances=np.linalg.norm(P-C,axis=1); ids=ids[np.argsort(distances[ids])]
    # Report a small depth-stratified candidate set (not nearest surface certainty).
    picks=np.unique(np.rint(np.linspace(0,max(0,len(ids)-1),min(12,len(ids)))).astype(int))
    floor=room['room'].get('floor',{}); n=np.asarray(floor.get('plane',{}).get('normal',[0,1,0]),float); off=floor.get('plane',{}).get('offset')
    floors=[]
    if off is not None:
        for i in idx:
            divisor=float(d[i]@n)
            if abs(divisor)<1e-8:continue
            t=-(C@n+off)/divisor; p=C+t*d[i]
            if t>0 and any(inside_polygon(p[0],p[2],np.asarray(poly)) for poly in floor.get('outlines',[])):
                floors.append((i,p,t))
    walls=[]
    for j,w in enumerate(room['room'].get('walls',[])):
        a=np.asarray(w.get('a'),float); b=np.asarray(w.get('b'),float)
        if a.shape!=(3,) or b.shape!=(3,):continue
        h=float(w.get('height',0)); edge=b-a
        normal=np.cross(edge,[0,1,0]); norm=np.linalg.norm(normal)
        if norm<1e-9:continue
        normal/=norm; den=d[idx]@normal
        goodden=abs(den)>1e-8; t=np.divide((a-C)@normal,den,out=np.full(len(idx),-1.),where=goodden)
        points=C+t[:,None]*d[idx]; along=(points[:,[0,2]]-a[[0,2]])@edge[[0,2]]/np.dot(edge[[0,2]],edge[[0,2]])
        base=a[1]+along*edge[1]; ok=(t>0)&(along>=0)&(along<=1)&(points[:,1]>=base)&(points[:,1]<=base+h)
        if ok.any():walls.append({'anchor':f'vertical-surface-{j}','raySamples':int(ok.sum()),'candidateXYZ':np.median(points[ok],axis=0).tolist(),'depthRange':[float(t[ok].min()),float(t[ok].max())],'quality':'provisional vertical surface; may be furniture'})
    points=[{'landmarkIndex':int(i),'xyz':P[i].tolist(),'distanceFromCamera':float(distances[i])} for i in ids[picks]]
    hitFloor={'raySamples':len(floors),'candidateXYZ':np.median([x[1] for x in floors],axis=0).tolist(),'depthRange':[float(min(x[2] for x in floors)),float(max(x[2] for x in floors))]} if floors else None
    receipt['geometryOnly']=True
    return {'schema':1,'operation':'resolve_crop','coordinateFrame':'station-display','units':tr.get('units'),'mapReference':tr.get('reference'),'mapTransformSha256':th,'mapPointCount':len(P),'camera':receipt,'region':r.tolist(),'originXYZ':C.tolist(),'rayCone':{'method':'sampled calibrated unit directions, not bounded depth','validSampleCount':len(idx),'totalSamples':len(grid),'centerDirectionXYZ':center[0].tolist() if centerOk[0] else None,'samples':[{'uv':grid[i].tolist(),'directionXYZ':d[i].tolist()} for i in idx if i%4==0 or i in (0,16,272,288)],'partialCalibration':len(idx)<len(grid)},'historicalMapCandidates':{'landmarkCount':len(ids),'depthRange':[float(distances[ids[0]]),float(distances[ids[-1]])] if len(ids) else None,'landmarks':points,'floorIntersection':hitFloor,'verticalSurfaceIntersections':walls},'description':f'{source} camera crop covers {len(idx)} of {len(grid)} sampled calibrated rays, with {len(ids)} historical map landmarks, {len(floors)} sampled floor intersections and {len(walls)} possible vertical surfaces. No object depth, visibility or identity is established.','uncertainty':'Historical reconstruction can be incomplete or changed; nearest sparse point or surface is not proof of current object location. Persist this exact lens/generation/frame ray evidence; link to a world anchor only after independent depth or matched evidence.'}

def object_hypotheses(state):
    """Same learned inventory boundary for the layout and anchor readers."""
    annotation=state/'calibration/object-anchors-experimental.json'
    reset=optional(state/'housebot-learning-boundary.json')
    prior=reset.get('previousHypothesesSha256') if reset.get('schema')==1 else None
    return [] if prior and annotation.is_file() and sha(annotation)==prior else optional(annotation).get('anchors',[])

def camera_anchor(state,source,map_hash,authority=None):
    """One registration snapshot for read-only anchor and layout queries."""
    import re
    if not isinstance(source,str) or not re.fullmatch('[A-Za-z0-9_-]{1,80}',source):
        return None
    try:
        data=(state/'calibration'/f'{source}-registration.json').read_bytes()
        reg=json.loads(data.decode('utf-8-sig'))
        if not reg.get('registeredAt') or reg.get('mapFrameSha256',map_hash)!=map_hash:
            return None
        xyz=vec(reg['position_display'],3).tolist()
    except (ValueError,TypeError,KeyError,OSError,AttributeError,OverflowError):
        return None
    signature=hashlib.sha256(data).hexdigest()
    if authority is None:authority=optional(state/'camera-calibration-status.json')
    a=(authority.get('sources')or{}).get(source)or{}
    current=(a.get('validCameraGeometry') is True and a.get('registrationSha256')==signature and
             -.5<=time.time()-(stamp(a.get('observedAt')) or 0)<=3.5)
    return dict(id='camera:'+source,name=source+' camera',xyz=xyz,status='camera registration last-known',
                registrationGeneration=reg['registeredAt'],registrationSha256=signature,currentAuthority=current)

def anchors(state):
    room,tr,B,th=map_data(state); out=[];unlocated=[]
    authority=optional(state/'camera-calibration-status.json')
    for item in room['cameras']:
        s=item.get('id')
        if not isinstance(s,str) or not __import__('re').fullmatch('[A-Za-z0-9_-]{1,80}',s):continue
        record=camera_anchor(state,s,th,authority)
        if record:out.append(record)
        else:unlocated.append(s)
    for j,w in enumerate(room['room'].get('walls',[])):
        out.append({'id':f'vertical-surface-{j}','name':f'Provisional vertical surface {j}','xyz':((np.asarray(w['a'])+w['b'])/2+np.array([0,w['height']/2,0])).tolist(),'status':'historical measured plane candidate; may be furniture','observations':w.get('observations')})
    for j,p in enumerate(room['room'].get('floor',{}).get('outlines',[])):
        out.append({'id':f'floor-vertex:{j}:0','name':f'Measured floor contour {j}, vertex 0','xyz':p[0],'status':'historical measured floor boundary sample'})
    hypotheses=object_hypotheses(state)
    return {'schema':1,'operation':'anchors','coordinateFrame':'station-display','units':tr['units'],'mapTransformSha256':th,'axes':{'x':'map X, sign as calibrated','y':'map up direction; measured floor slightly tilted','z':'map Z, sign as calibrated','compass':'unknown; no measured north reference'},'anchors':out,'unlocatedCameras':unlocated,'provisionalObjectHypotheses':[{'label':h.get('label'),'xyz':h.get('anchor'),'spread':h.get('spread'),'status':'model-grounded historical hypothesis; owner label review does not verify XYZ or identity'} for h in hypotheses if h.get('anchor')]}

def relation(state,a,b,viewpoint=None,forward=None):
    ar=anchors(state); lookup={x['id']:x for x in ar['anchors']}
    def point(v):
        if isinstance(v,str):
            if v not in lookup:raise ValueError('unknown measured anchor ID')
            return vec(lookup[v]['xyz'],3)
        return vec(v,3)
    A=point(a);B=point(b);delta=B-A; result={'schema':1,'operation':'relation','units':ar['units'],'coordinateFrame':'station-display','mapTransformSha256':ar['mapTransformSha256'],'fromXYZ':A.tolist(),'toXYZ':B.tolist(),'deltaXYZ':delta.tolist(),'distance':float(np.linalg.norm(delta)),'horizontalDistanceXZ':float(np.linalg.norm(delta[[0,2]])),'mapAxes':{'x':'positive' if delta[0]>0 else 'negative' if delta[0]<0 else 'same','y':'above' if delta[1]>0 else 'below' if delta[1]<0 else 'same','z':'positive' if delta[2]>0 else 'negative' if delta[2]<0 else 'same'},'compass':'unknown'}
    if viewpoint is not None:
        if forward is not None:raise ValueError('choose camera viewpoint or explicit forward, not both')
        if not isinstance(viewpoint,str) or not viewpoint.startswith('camera:'):raise ValueError('camera viewpoint ID required')
        source=viewpoint.split(':',1)[1]; _,_,basis,_,reg,receipt=view(state,source)
        # Camera local x is image right, z forward; remove vertical component for room-relative horizontal.
        F=np.array([0,0,1.])@np.asarray(reg['R_world_to_camera'])@basis; R=np.array([1.,0,0])@np.asarray(reg['R_world_to_camera'])@basis
        F[1]=R[1]=0; F/=np.linalg.norm(F); R-= (R@F)*F; R/=np.linalg.norm(R)
        result['viewpointReceipt']=receipt
    elif forward is not None:
        F=vec(forward,3);F[1]=0;F/=np.linalg.norm(F);R=np.cross(F,[0,1.,0]);R/=np.linalg.norm(R)
    else:
        result['description']='Map-axis displacement only; left/right/front/back require an explicit viewpoint or direction.';return result
    if not np.isfinite(F).all() or not np.isfinite(R).all():raise ValueError('horizontal viewpoint direction undefined')
    lateral=float(delta@R);longitudinal=float(delta@F)
    result.update({'directionBasis':{'forwardXYZ':F.tolist(),'rightXYZ':R.tolist()},'relative':{'rightward':lateral,'forward':longitudinal},'description':f'Target displacement is {abs(lateral):.3f} units to the {"right" if lateral>=0 else "left"} and {abs(longitudinal):.3f} units {"forward" if longitudinal>=0 else "backward"} of the reference in the specified horizontal viewpoint. Compass unknown; units unscaled.'});return result

def match_points(state,observations):
    if not isinstance(observations,list) or len(observations)<2 or len(observations)>8:raise ValueError('two to eight distinct camera observations required')
    centers=[];dirs=[];receipts=[];seen=set();mapHash=None
    for o in observations:
        s=o['source'];uv=vec(o['uv'],2)
        if s in seen or not np.all((uv>=0)&(uv<=1)):raise ValueError('unique cameras and normalized pixels required')
        seen.add(s);room,tr,B,th,reg,rec=view(state,s)
        if mapHash is not None and th!=mapHash:raise ValueError('map basis changed')
        mapHash=th;d,ok=rays(uv.reshape(1,2),reg,B)
        if not ok[0]:raise ValueError('pixel outside calibrated support')
        centers.append(np.asarray(reg['position_display'],float));dirs.append(d[0]);receipts.append({**rec,'uv':uv.tolist(),'matchingEvidence':o.get('matchingEvidence','caller-proposed correspondence; not independently verified')})
    return {'schema':1,'operation':'match_points','coordinateFrame':'station-display','units':tr['units'],
            'mapTransformSha256':mapHash,'observations':receipts,'geometryOnly':True,
            **intersect_bearings(centers,dirs)}


def intersect_bearings(centers,dirs):
    # Current observations and retained exposures use the same geometry.
    C=np.asarray(centers);D=np.asarray(dirs)
    A=np.eye(3)[None,:,:]-D[:,:,None]*D[:,None,:]
    normal=A.sum(0);b=np.einsum('nij,nj->i',A,C)
    angles=[math.degrees(math.acos(np.clip(abs(x@y),-1,1))) for i,x in enumerate(D) for y in D[i+1:]]
    cond=float(np.linalg.cond(normal))
    base={'rayAngleMinDegrees':min(angles),'rayAngleMaxDegrees':max(angles),'conditionNumber':cond if math.isfinite(cond) else None,'objectIdentityVerified':False}
    if not math.isfinite(cond) or cond>1e4 or max(angles)<3:return {**base,'point':None,'description':'Insufficient ray intersection geometry; correspondence location remains unresolved.'}
    P=np.linalg.solve(normal,b);depth=np.sum((P-C)*D,axis=1);res=np.linalg.norm(np.einsum('nij,nj->ni',A,P-C),axis=1)
    if np.any(depth<=0):return {**base,'point':None,'description':'Proposed rays do not meet forward of all cameras.'}
    # No arbitrary acceptance threshold: report residual and angular uncertainty, retain hypothesis.
    return {**base,'point':P.tolist(),'rayResiduals':res.tolist(),'depths':depth.tolist(),'maxRayResidual':float(res.max()),'description':'Least-squares intersection conditional on independently matched same physical point. Numeric residual alone cannot verify the match, visibility, identity, or simultaneity.'}


def query(state,args):
    state=Path(state);op=args['operation']
    if op=='resolve_crop':return crop(state,args['source'],args['region'])
    if op=='anchors':return anchors(state)
    if op=='match_points':return match_points(state,args['observations'])
    if op=='relation':return relation(state,args['from'],args['to'],args.get('viewpoint'),args.get('forward'))
    raise ValueError('unknown operation')
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--state',required=True);p.add_argument('--args',required=True);a=p.parse_args()
    print(json.dumps(query(a.state,json.loads(a.args)),allow_nan=False,separators=(',',':')))
