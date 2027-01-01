"""Common independent camera authority; camera and pose eligibility are distinct."""
import datetime as dt,re
def stamp(x):
    try:return dt.datetime.fromisoformat(x.replace('Z','+00:00')).timestamp()
    except (ValueError,TypeError,AttributeError):return None
def digest(x):return isinstance(x,str) and re.fullmatch('[a-f0-9]{64}',x) is not None

def guard_camera(source,reg,reg_sha,epoch,authority,pose,pose_at,now):
    t=now.timestamp();a=authority.get('sources',{}).get(source,{})
    observed=stamp(a.get('observedAt'));updated=stamp(authority.get('updatedAt'));pt=stamp(pose_at)
    gen=reg.get('registeredAt');lc=reg.get('lensCalibration') or {};opt=reg.get('opticalModel') or {};lens=lc.get('epoch')
    fixed=opt.get('kind')=='pinhole-radial-v1' and not epoch
    lens_ok=bool(lc.get('validated') is True and lens and lens==a.get('lensEpoch') and (fixed or (epoch.get('source')==source and epoch.get('phase')=='settled' and epoch.get('epoch')==lens and epoch.get('requestedMode')==epoch.get('readbackMode')==lc.get('requestedMode')==lc.get('reportedMode'))))
    fresh=updated is not None and observed is not None and -.5<=t-updated<=2.5 and -.5<=t-observed<=2.5
    exact=bool(authority.get('authority')=='independent-camera-registration' and a.get('source')==source and gen and a.get('registrationGeneration')==gen and digest(reg_sha) and a.get('registrationSha256')==reg_sha and digest(a.get('frameSha256')))
    stable=bool(a.get('state')=='registered' and a.get('validCameraGeometry') is True and a.get('alignment',{}).get('status')=='stable' and not a.get('relocalizeRequested'))
    current=bool(fresh and exact and stable and lens_ok)
    pm=(pose or {}).get('camera_motion',{});pose_sha=(pose or {}).get('brokerFrameSha256');posegen=pm.get('registrationGeneration')
    pose_current=bool(current and pt is not None and -.15<=t-pt<1 and pm.get('authority')=='independent-camera-registration' and pm.get('status')=='stable' and not pm.get('needsRelocalization') and posegen==gen and pm.get('registrationSha256')==reg_sha and pm.get('lensEpoch')==lens and pm.get('observedAt')==pose_at and digest(pose_sha) and pm.get('snapshotSha256')==pose_sha)
    reason=a.get('reason') or 'independent camera authority unavailable'
    if not fresh:reason='independent camera witness stale or unavailable'
    elif not exact:reason='exact camera registration generation/hash acknowledgement pending'
    elif not lens_ok:reason='current optical epoch not acknowledged'
    elif not stable:reason=a.get('reason') or 'independent camera alignment unverified'
    return {'source':source,'registrationGeneration':gen,'registrationSha256':reg_sha,'lensEpoch':lens,'markerGeneration':a.get('registrationGeneration'),'poseGeneration':posegen,'markerObservedAt':a.get('observedAt'),'markerAgeSeconds':round(t-observed,3) if observed is not None else None,'motionStatus':a.get('alignment',{}).get('status','unknown'),'validForWorldGeometry':current,'validForPoseGeometry':pose_current,'cameraOnlyAuthority':True,'relocalizeRequested':bool(fresh and exact and lens_ok and a.get('relocalizeRequested')),'reason':reason,'guardedAt':now.isoformat(),'poseReason':'exact same-generation pose witness' if pose_current else 'pose frame has no current exact independent witness'}
