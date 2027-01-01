"""Measured floor footprint and experimental one-camera ankle-to-plane localization."""
import argparse, datetime as dt, json, sqlite3,time,uuid,hashlib
from pathlib import Path
import numpy as np, cv2
from scipy.spatial.transform import Rotation
try:
    from .camera_lens import uses_shared_projection,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv
except ImportError:
    from camera_lens import uses_shared_projection,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv

from track_filter import fuse,plausible
from motion_prior import MotionTrackFilter as TrackFilter,roi_payload
from partial_body_position import partial_position
from stereo_pose import single
FILTER=TrackFilter()
from camera_validity import independent_camera_guard
from camera_transform import display_camera_geometry
from camera_registration_runtime import external_sources,read as read_camera_document,stamp as calibration_stamp
from lens_trial_guard import lens_trial,commanding_pose_window,read as lens_epoch_read,timestamp as lens_stamp
GUARD_PUBLISHED=(None,0.0)
def publish_registration_guard(root,states,now):
    global GUARD_PUBLISHED
    signature=tuple((k,v['registrationGeneration'],v['validForWorldGeometry'],v['relocalizeRequested'],v['reason'],v.get('validForPoseGeometry'),v.get('validForPoseGeometryThrough'),v.get('poseGeometryObservedAt')) for k,v in sorted(states.items()));tick=time.monotonic()
    if signature==GUARD_PUBLISHED[0] and tick-GUARD_PUBLISHED[1]<.5:return
    value={'schema':1,'updatedAt':now.isoformat(),'sources':states};path=root/'camera-registration-validity.json';temp=path.with_suffix('.tmp')
    try:temp.write_text(json.dumps(value,separators=(',',':')),encoding='utf8');temp.replace(path);GUARD_PUBLISHED=(signature,tick)
    except OSError:pass

WALL_CACHE=(None,[])
def supported_walls(root):
    global WALL_CACHE
    path=root/'calibration/normal-light-20261227-2212/scan/architectural-wireframe.json'
    try:
        version=path.stat().st_mtime_ns
        if WALL_CACHE[0]!=version:
            j=json.loads(path.read_text());WALL_CACHE=(version,[(w['floorA'],w['floorB']) for w in j.get('walls',[]) if w.get('status')=='supported' and w.get('confidence',0)>=.75])
    except (OSError,ValueError,KeyError,TypeError):return []
    return WALL_CACHE[1]


FLOOR_CACHE=(None,-1e9,None)
def measured_footprint(root,n,d):
    # Consume the currently active world graph, not a dated scan path.
    # This numeric graph is written by the canonical architecture consumer.
    # Its hot file changes continuously: revalidate at bounded cadence.
    global FLOOR_CACHE
    root=Path(root);tick=time.monotonic()
    if FLOOR_CACHE[0]==root and tick-FLOOR_CACHE[1]<10:return FLOOR_CACHE[2]
    previous=FLOOR_CACHE[2] if FLOOR_CACHE[0]==root else None
    try:
        graph=json.loads((root/'zone-world-state.json').read_text())['graph'];q=np.asarray(graph['floorPolygon'],float)
        ev=graph.get('geometryEvidence') or {}
        if graph.get('coordinateFrame')!='station-display' or q.ndim!=2 or q.shape[1]!=3 or len(q)<3 or not np.isfinite(q).all() or not ev.get('landmarks') or not ev.get('registeredViews'):raise ValueError('no measured active geometry')
        residual=float(np.max(np.abs(q@n+d)))
        # Existing measured legacy floor inlier tolerance .055; current active
        # graph plane alignment must agree to twice that calibration tolerance.
        if residual>2*.055:raise ValueError('inconsistent active floor plane')
        footprint={'polygon':q[:,[0,2]].astype(np.float32),'mapTolerance':residual+.055,'geometryVersion':graph.get('version')}
        FLOOR_CACHE=(root,tick,footprint)
        return footprint
    except (OSError,ValueError,KeyError,TypeError):
        # Short atomic-read failure retains previous verified graph; otherwise
        # use existing legacy fallback until canonical architecture is available.
        FLOOR_CACHE=(root,tick,previous);return previous

def footprint_evidence(pos,footprint,lo,hi,cam=None,n=None,d=None):
    pos=np.asarray(pos,float)
    if not np.isfinite(pos).all():return False,None,None
    if footprint is None:
        return not (np.any(pos[[0,2]]<lo-1.5) or np.any(pos[[0,2]]>hi+1.5)),None,None
    signed=float(cv2.pointPolygonTest(footprint['polygon'],tuple(pos[[0,2]]),True));margin=footprint['mapTolerance']
    if cam is not None and n is not None:
        delta=np.asarray(cam['position_display'])-pos;distance=np.linalg.norm(delta);incidence=abs(n@delta)/max(distance,1e-6)
        # Native held-out reprojection error gives first-order ground-ray uncertainty.
        # Preserve existing 1.5-unit maximum allowance; never clamp to wall.
        pix=float(cam.get('p90_reprojection_px',0))
        margin=min(1.5,margin+distance*pix/max(float(cam.get('f',1))*incidence,1e-6))
    return signed>=-margin,signed,margin

def ground_anchor(pose,world,cam,B,R,C,n,d,scale,footprint,lo,hi):
    indexed=[(j,project(pose[j],cam,B,n,d,C,R)) for j in (27,28,29,30,31,32)]
    valid=[v for _,v in indexed if v is not None];contacts=[v for j,v in indexed if j>=29 and v is not None]
    if len(valid)>=2:
        # Heel/toe are physical contacts; ankles are raised. Existing visibility
        # threshold retained; low body-relative 2D fit residual cannot replace depth.
        root=np.median(contacts if len(contacts)>=2 else valid,axis=0)
        accepted,signed,margin=footprint_evidence(root,footprint,lo,hi,cam,n,d)
        if accepted:return {'position':root.tolist(),'method':'camera-floor observed foot intersection','quality':'provisional camera-floor intersection','footLandmarks':len(valid),'contactLandmarks':len(contacts),'partialLocalization':False,'rootProjectionError':None,'rootHeight':None,'footprintSignedDistance':signed,'footprintTolerance':margin}
    # Missing/physically unsupported floor contacts only: provisional monocular fit.
    part=partial_position(pose,world,cam,B,R,C,n,d,scale) if scale is not None else None
    if not part:return None
    accepted,signed,margin=footprint_evidence(part['position'],footprint,lo,hi,cam,n,d)
    if not accepted:return None
    return {'position':part['position'],'method':'learned partial body ray fit','quality':part['quality'],'footLandmarks':len(valid),'contactLandmarks':len(contacts),'partialLocalization':True,'rootProjectionError':part['medianRayProjectionPx'],'rootHeight':part['rootHeight'],'footprintSignedDistance':signed,'footprintTolerance':margin}

def init_scene(root):
    base=root/'calibration';t=json.loads((base/'reference-display-transform.json').read_text())
    cal=json.loads((base/'floor-plane-experiment.json').read_text())
    center=np.array(t['center']);B=np.array(t['basis']);n=np.array(cal['normal_display']);d=cal['offset_display']
    p=[]
    for line in (base/'gecko-scan/retry-cross/exports/0/points3D.txt').read_text().splitlines():
        if not line or line.startswith('#'):continue
        f=line.split()
        if float(f[7])<2 and (len(f)-8)//2>=3:p.append([float(z) for z in f[1:4]])
    p=(np.array(p)-center)@B
    floor=p[np.abs(p@n+d)<.055]
    xz=floor[:,[0,2]]
    lo,hi=np.percentile(xz,[1,99],axis=0)
    xz=xz[((xz>=lo)&(xz<=hi)).all(1)]
    res=.10; origin=lo-.4
    q=np.round((xz-origin)/res).astype(int); dims=np.ceil((hi-origin+.4)/res).astype(int)+1
    mask=np.zeros((dims[1],dims[0]),dtype=np.uint8)
    mask[q[:,1],q[:,0]]=255
    mask=cv2.dilate(mask,np.ones((3,3),np.uint8))
    mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((7,7),np.uint8))
    contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    outlines=[]
    for c in sorted(contours,key=cv2.contourArea,reverse=True):
        if cv2.contourArea(c)*res**2<.35:continue
        poly=cv2.approxPolyDP(c,2.0,True).reshape(-1,2)*res+origin
        if len(poly)<3:continue
        outlines.append([[float(x),float((-d-n[0]*x-n[2]*z)/n[1]),float(z)] for x,z in poly])
    live=cal['living'];R=np.array(live['R_world_to_camera']);C=np.array(live['position_display'])
    camera_in_display=B.T@R.T
    # A camera's camera-coordinate orientation; quaternion xyzw.
    orientation=Rotation.from_matrix(camera_in_display).as_quat().tolist()
    scene=json.loads((root/'station-room.json').read_text())
    scene['room']['floor']={'outlines':outlines,'plane':{'normal':n.tolist(),'offset':d},'observedPoints':len(floor),
                            'method':'observed floor plane and closed contours, not a survey or inferred walls'}
    scene['room']['walls']=json.loads((base/'wall-display.json').read_text()) if (base/'wall-display.json').exists() else []
    scene['cameras']=[{'id':'kitchen','status':'localizing'},{'id':'living','status':'provisional registration','position':C.tolist(),'orientation':orientation}]
    scene['calibration']={'state':'registered','method':'one camera approximate SuperView; floor-plane estimate, no stereo calibration','id':'living-colmap-floor-v1'}
    scene['poses3d']=[]
    print('floor polygons',len(outlines),'floor samples',len(floor),flush=True)
    footprint=measured_footprint(root,n,d)
    if footprint is not None:lo=footprint['polygon'].min(0);hi=footprint['polygon'].max(0)
    return scene,live,B,n,d,C,R,lo,hi

def project(landmark,live,B,n,d,C,R):
    if min(landmark.get('visibility') or 0,landmark.get('presence') or 0)<.55:return None
    x,y=landmark['x'],landmark['y']
    if not (0<=x<=1 and 0<=y<=1):return None
    if uses_shared_projection(live):
        q=ray_one([x,y],live)
        if q is None:return None
        ray=(R.T@q)@B;denom=n@ray
        if denom>=-.05:return None
        distance=-(n@C+d)/denom
        return C+distance*ray if distance>0 else None
    v=np.array([x*1920-live['cx'],y*1080-live['cy']])/live['f']
    v[0]*=1-live.get("stretch",0)*min((v[0]*live["f"]/960)**2,1)
    rad=np.linalg.norm(v);theta=rad
    for _ in range(10):theta-=(theta+live['k']*theta**3-rad)/(1+3*live['k']*theta**2)
    if theta>=1.52:return None
    xy=v*np.tan(theta)/max(rad,1e-8)
    ray=(R.T@np.array([xy[0],xy[1],1.]))@B
    denom=n@ray
    if denom>=-0.05:return None
    dist=-(n@C+d)/denom
    if dist<=0:return None
    return C+dist*ray

def rig_targets(world,R,B,stamp):
    if len(world)!=33:return None
    if not all(np.isfinite([l["x"],l["y"],l["z"]]).all() for l in world):return None
    camera=np.array([[l["x"],l["y"],l["z"]] for l in world])
    # MediaPipe axes: x right, y down, z camera-relative depth. Convert directions to map display axes.
    coords=(camera@R)@B
    pelvis=(coords[23]+coords[24])/2
    shoulder=(coords[11]+coords[12])/2
    def joint(i):return (coords[i]-pelvis).tolist()
    targets={"pelvis":[0.,0.,0.],"spine":((shoulder-pelvis)*.5).tolist(),"neck":(shoulder-pelvis).tolist(),"head":joint(0)}
    for label,indices in [("left",(11,13,15)),("right",(12,14,16)),("left_leg",(23,25,27,31)),("right_leg",(24,26,28,32))]:
        for i,k in enumerate(indices):
            if (world[k].get("visibility") or 0)>=.4:targets[label+"_"+str(i)]=joint(k)
    return {"joints":targets,"space":"body-relative, room-oriented, inferred monocular","observedAt":stamp}
def update(root,scene,live,B,n,d,C,R,lo,hi):
    db=sqlite3.connect(root/'observations.sqlite',timeout=4)
    now=dt.datetime.now(dt.timezone.utc); positions=[]; cameras=[]; by_source={}; world_cameras={}; guard_states={}; invalid_sources=set();source_aliases={}
    scale=None;footprint=measured_footprint(root,n,d)
    if footprint is not None:lo=footprint['polygon'].min(0);hi=footprint['polygon'].max(0)
    try:
        learned=json.loads((root/'calibration/automatic-body-scale-experiment.json').read_text())['results'][0]
        if learned['scaleSamples']>=100 and abs(learned['firstHalfScale']-learned['secondHalfScale'])/learned['scaleMedian']<.10:scale=float(learned['scaleMedian'])
    except (OSError,ValueError,KeyError,TypeError):pass
    for src in dict.fromkeys(('living','kitchen',*external_sources(root))):
        path=root/'calibration'/f'{src}-registration.json'
        cam=json.loads(path.read_text()) if path.exists() else live if src=='living' else None
        if not cam:
            invalid_sources.add(src);cameras.append({'id':src,'status':'localizing'});continue
        camR=np.array(cam['R_world_to_camera']);camC=np.array(cam['position_display'])
        marker=root/'calibration'/f'{src}-motion-state.json'; motion=json.loads(marker.read_text()) if marker.exists() else {}
        row=db.execute("SELECT id,observed_at,payload FROM observations WHERE source=? AND kind='pose' ORDER BY observed_at DESC, id DESC LIMIT 1",(src,)).fetchone()
        data=json.loads(row[2]) if row else {}
        authority=read_camera_document(root/'camera-calibration-status.json')
        registration_sha=hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
        guard,motion=independent_camera_guard(src,cam,registration_sha,authority,data.get('camera_motion',{}),row[1] if row else None,now)
        trial=None if src in external_sources(root) else lens_trial(root,src)
        if trial and trial.get('active'):
            # A 7Hz pose row can be newer than the independently verified 2Hz old-optics snapshot.
            # Query the newest pose no later than its verified timestamp, rather than using new pixels.
            epoch=lens_epoch_read(root/f'camera-lens-epoch-{src}.json') or {};old_row=None;old_pose=None
            cap=lens_stamp(epoch.get('lastVerifiedOldFrameAt')) if epoch.get('phase')=='commanding' else None
            if cap is not None and -.1<=now.timestamp()-cap<=.75:
                cap_iso=dt.datetime.fromtimestamp(cap,dt.timezone.utc).isoformat()
                old_row=db.execute("SELECT id,observed_at,payload FROM observations WHERE source=? AND kind='pose' AND observed_at<=? ORDER BY observed_at DESC,id DESC LIMIT 1",(src,cap_iso)).fetchone()
                if old_row:
                    old_data=json.loads(old_row[2])
                    if old_data.get('camera_motion',{}).get('registrationGeneration')==cam.get('registeredAt'):
                        old_pose=commanding_pose_window(root,src,cam,guard,old_row[1],now)
                        if old_pose:row=old_row;data=old_data
            guard={**guard,'validForWorldGeometry':False,'validForPoseGeometry':False,'relocalizeRequested':False,'reason':'deliberate lens trial; current world geometry held','lensTrialId':trial.get('trialId'),**(old_pose or {})}
        elif trial and trial.get('restoring'):guard={**guard,'lensTrialId':trial.get('trialId'),'lensTrialRestoring':True}
        guard_states[src]=guard
        state='provisional registration' if guard['validForWorldGeometry'] else 'registration unverified; re-localizing'
        if src in external_sources(root) and not guard['validForWorldGeometry']:
            cameras.append({'id':src,'status':state,'motion':{'registrationGeneration':cam.get('registeredAt'),'registrationValidity':guard}});invalid_sources.add(src);continue
        camera_position,camera_orientation,camera_transform=display_camera_geometry(src,cam,registration_sha,authority if guard['validForWorldGeometry'] else {},B)
        cameras.append({'id':src,'status':state,'position':camera_position,'orientation':camera_orientation,'cameraTransformProvider':camera_transform.get('provider') if camera_transform else None,'registeredPoints':cam.get('registered_points'),'lensModel':cam.get('lensModel'),'opticalModel':cam.get('opticalModel'),'lensCalibration':cam.get('lensCalibration'),'motion':{**motion,'needsRelocalization':guard['relocalizeRequested'],'registrationValidity':guard}})
        if not (guard['validForWorldGeometry'] or guard.get('validForPoseGeometry')):invalid_sources.add(src);continue
        if cam.get('registeredAt') and guard['validForWorldGeometry']:world_cameras[src]=cam
        tracks=[]
        if not guard.get('validForPoseGeometry'):invalid_sources.add(src)
        if row and guard.get('validForPoseGeometry'):
            idx,stamp,raw=row; age=(now-dt.datetime.fromisoformat(stamp)).total_seconds()
            if -.15<=age<1.0 and 'full_crop_v' in data.get('model',''):
                for i,pose in enumerate(data.get('poses',[])):
                    ids=data.get('pose_track_ids',[]);alias=(src,ids[i]) if i<len(ids) and ids[i] is not None else None
                    if alias is not None and age<=.45 and data.get('camera_motion',{}).get('registrationGeneration')==cam.get('registeredAt') and sum(min(j.get('visibility') or 0,j.get('presence') or 0)>=.5 for j in pose)>=7:source_aliases[alias]=dt.datetime.fromisoformat(stamp).timestamp()
                    worlds=data.get('poses_world',[])
                    if i>=len(worlds):continue
                    r=rig_targets(worlds[i],camR,B,stamp);ok,horizontal=plausible(worlds[i],r)
                    if not ok:continue
                    anchor=ground_anchor(pose,worlds[i],cam,B,camR,camC,n,d,scale,footprint,lo,hi)
                    if not anchor:continue
                    pos=np.asarray(anchor['position'])
                    track={**anchor,'observedAt':stamp,'source':src,'observationId':idx,'rigPose':r,'_horizontal':horizontal}
                    track['rigPose']=single(pose,cam,B,camR,pos,n,d,stamp,src)
                    track['_registrationMatched']=data.get('camera_motion',{}).get('registrationGeneration')==cam.get('registeredAt')
                    if scale is not None and track.get('rigPose') is not None:track['rigPose']['roomScale']=scale
                    pelvis=(track.get('rigPose') or {}).get('joints',{}).get('pelvis')
                    if not anchor['partialLocalization'] and pelvis is not None:track['rootHeight']=float(n@np.asarray(pelvis)+d)
                    ids=data.get('pose_track_ids',[]);track['_sensorTrack']=(src,ids[i]) if i<len(ids) and ids[i] is not None else None;track['_pose']=pose;track['_camera']=cam;track['_sourceEvidence']={src:{'observationId':idx,'observedAt':stamp,'registrationGeneration':cam.get('registeredAt'),'registrationMatched':track['_registrationMatched'],'pose':pose,'position':track['position'],'rigPose':track['rigPose'],'partialLocalization':track.get('partialLocalization',True),'footLandmarks':track.get('footLandmarks'),'quality':track.get('quality'),'horizontal':horizontal}};tracks.append(track)
        by_source[src]=tracks
    db.close()
    publish_registration_guard(root,guard_states,now)
    # Immediately discard any prior geometry influenced by a now-invalid camera; do not
    # carry stale stereo skeletons/ROI through a lens move or generation transition.
    FILTER.invalidate_sources(invalid_sources,now)
    scene['registrationValidity']=guard_states
    raw=fuse(by_source.get('living',[]),by_source.get('kitchen',[]),B,n,d,lo,hi,floor_ok=lambda p: footprint_evidence(p,footprint,lo,hi)[0])
    FILTER.configure(n,d,scale,supported_walls(root))
    positions=FILTER.update(raw,now,source_aliases)
    scene['motionBeliefs']=FILTER.beliefs;scene['motionPrior']={'method':'time-aware constant velocity Kalman and supported wall forecast','rejectedSameAliasOutliers':FILTER.rejected,'supportedWalls':len(FILTER.walls),'beliefSeparateFromObservedTracks':True,'continuity':dict(FILTER.continuity),'trackRunId':FILTER.run_id,'identityScope':'anonymous floor-tracker process; no cross-run personal identity'}
    try:
        target=root/'expected-pose-roi.json';temp=root/'expected-pose-roi.json.tmp';temp.write_text(json.dumps(roi_payload(FILTER,now,world_cameras,B),separators=(',',':')),encoding='utf8');temp.replace(target)
    except (OSError,ValueError):pass
    scene['cameras']=cameras;scene['trackedPositions']=positions;scene['occupancy']={'confirmedPeople':len(positions),'rawCandidates':len(raw),'method':'anatomical 2-view ray matching and temporal consistency; provisional count'}
    scene['calibration']={'state':'registered' if any(c['status']=='provisional registration' for c in cameras) else 'localizing','method':'approximate SuperView image-to-map registration; floor-plane projection and anonymous proximity association','id':'two-camera-floor-v2'}
    scene['updatedAt']=now.isoformat();tmp=root/'station-room.json.tmp';tmp.write_text(json.dumps(scene,separators=(',',':')),encoding='utf8')
    for _ in range(3):
        try:tmp.replace(root/'station-room.json');break
        except PermissionError:time.sleep(.01)
    return positions
def reserve_track_namespace(root,scene):
    # Reserve a monotonic numeric ID range per floor-tracker process. IDs remain strings
    # and never imply personal identity or a link to an earlier run.
    path=root/'floor-track-sequence.json';previous=0
    try:previous=int(json.loads(path.read_text()).get('nextReservedStart',0))
    except (OSError,ValueError,TypeError):pass
    old=[]
    for q in (scene.get('trackedPositions') or [])+(scene.get('motionBeliefs') or []):
        key=str(q.get('trackId',''));tail=key.removeprefix('person-')
        if tail.isdigit():old.append(int(tail))
    start=max(int(time.time()*1000)*1000,previous,max(old,default=0)+1)
    namespace=uuid.uuid4().hex;value={'schema':1,'trackRunId':namespace,'reservedStart':start,'nextReservedStart':start+1000000,'createdAt':dt.datetime.now(dt.timezone.utc).isoformat(),'identityScope':'anonymous floor-tracker process run; no cross-run personal identity'}
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,separators=(',',':')),encoding='utf8')
    for _ in range(4):
        try:tmp.replace(path);break
        except PermissionError:time.sleep(.02)
    FILTER.serial=start;FILTER.run_id=namespace
    return value

def main():
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--once',action='store_true')
    a=p.parse_args();root=Path(a.state)
    scene,live,B,n,d,C,R,lo,hi=init_scene(root);reserve_track_namespace(root,scene)
    while True:
        try:
            positions=update(root,scene,live,B,n,d,C,R,lo,hi)
            if a.once:print('positions',len(positions));return
        except (OSError,sqlite3.Error,ValueError) as e: print(type(e).__name__,flush=True)
        time.sleep(.10)
if __name__=='__main__':main()








