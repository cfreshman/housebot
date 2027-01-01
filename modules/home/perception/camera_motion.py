"""Cheap background motion evidence, independent of person motion."""
from pathlib import Path
import cv2, numpy as np, json, time, datetime as dt,re

def stamp_seconds(s):
    try:return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
    except (AttributeError,TypeError,ValueError):return None

def same_stamp(a,b):
    x,y=stamp_seconds(a),stamp_seconds(b)
    return x is not None and y is not None and abs(x-y)<.0001

def lens_motion_gate(e,reg,stamp):
    """Do not classify command-driven optical remapping as physical mount movement."""
    if not isinstance(e,dict) or e.get('schema')!=1:return None
    phase=e.get('phase');lc=reg.get('lensCalibration') or {};lm=reg.get('lensModel') or {}
    if phase=='commanding':
        old=stamp_seconds(e.get('lastVerifiedOldFrameAt'));cur=stamp_seconds(stamp);start=stamp_seconds(e.get('startedAt'));sha=e.get('lastVerifiedOldFrameSha')
        exact=old is not None and cur is not None and start is not None and start-.5<=cur<=old and old-cur<=.75 and isinstance(sha,str) and re.fullmatch('[a-f0-9]{64}',sha) and same_stamp(e.get('previousRegistrationGeneration'),reg.get('registeredAt'))
        prev=e.get('previousRequestedMode');reported=e.get('previousReportedMode')
        if prev==reported==3:profile=not lm and (not lc or lc.get('requestedMode')==3)
        else:profile=lc.get('validated') is True and lc.get('epoch')==e.get('previousEpoch') and lc.get('requestedMode')==prev and lc.get('reportedMode')==reported and lm.get('validated') is True
        return 'verified-old' if exact and profile else 'intentional-pending'
    if phase!='settled':return 'intentional-pending'
    req,reported=e.get('requestedMode'),e.get('readbackMode')
    matched=lc.get('validated') is True and lc.get('epoch')==e.get('epoch') and lc.get('requestedMode')==req and lc.get('reportedMode')==reported
    if req==reported==3:
        if matched and not lm:return None
        # Legacy broad registration is acceptable only if acknowledged after the actual
        # fresh restored frame; never treat a prior alternate calibration as broad.
        fresh=stamp_seconds(e.get('firstFreshFrameAt'));registered=stamp_seconds(reg.get('registeredAt'))
        if not lm and (not lc or lc.get('requestedMode')==3) and fresh is not None and registered is not None and registered>=fresh:return None
        return 'intentional-pending'
    return None if matched and lm.get('validated') is True else 'intentional-pending'

class CameraMotion:
    def __init__(self, base):
        self.base=Path(base); self.base.mkdir(exist_ok=True); self.orb=cv2.ORB_create(nfeatures=900,fastThreshold=15);self.matcher=cv2.BFMatcher(cv2.NORM_HAMMING); self.last={};self.streak={};self.motion={};self.generation={};self.lensPending={}
    def features(self, image, masks=()):
        g=cv2.resize(cv2.cvtColor(image,cv2.COLOR_RGB2GRAY),(640,360));mask=np.full(g.shape,255,np.uint8)
        h,w=image.shape[:2]
        for x,y,x2,y2 in masks:
            cv2.rectangle(mask,(max(0,int(x*640/w)-8),max(0,int(y*360/h)-8)),(min(639,int(x2*640/w)+8),min(359,int(y2*360/h)+8)),0,-1)
        k,d=self.orb.detectAndCompute(g,mask);return g,k,d
    def compare(self, first, second):
        self._last_supported_homography = None
        g,a,da=first;gg,b,db=second
        if da is None or db is None:return {'status':'insufficient features','matches':0}
        matches=[pair[0] for pair in self.matcher.knnMatch(da,db,k=2) if len(pair)==2 and pair[0].distance<.72*pair[1].distance]
        if len(matches)<25:return {'status':'insufficient matches','matches':len(matches)}
        x=np.float32([a[m.queryIdx].pt for m in matches]);y=np.float32([b[m.trainIdx].pt for m in matches]);H,inliers=cv2.findHomography(x,y,cv2.RANSAC,3.0)
        if H is None:return {'status':'no global transform','matches':len(matches)}
        good=inliers.ravel().astype(bool);q=x[good]
        cells=len(set((int(v[0]//160),int(v[1]//90)) for v in q));ratio=float(good.mean());grid=np.float32([[[x,y]] for x in (80,320,560) for y in (45,180,315)]);mapped=cv2.perspectiveTransform(grid,H);shift=float(np.median(np.linalg.norm(mapped-grid,axis=2)))
        sound=len(q)>=25 and ratio>=.45 and cells>=5
        if sound:self._last_supported_homography = H
        return {'status':'moved' if sound and shift>=6 else 'stable' if sound and shift<=3 else 'uncertain','matches':len(matches),'inliers':int(len(q)),'inlierRatio':round(ratio,3),'coverageCells':cells,'globalShiftPx640':round(shift,2)}
    def observe(self,src,stamp,frame,boxes):
        now=time.monotonic();s=self.last.get(src);refpath=self.base/f'{src}.jpg';regpath=self.base/f'{src}-registration.json';reg={};gen=0
        if regpath.exists():
            try:
                reg=json.loads(regpath.read_text());gen=reg.get('registeredAt',0);refpath=self.base/reg.get('keyframe',refpath.name)
            except (OSError,ValueError):pass
        ep=self.base.parent/f'camera-lens-epoch-{src}.json';epoch=None;epoch_unreadable=False
        try:epoch=json.loads(ep.read_text()) if ep.exists() else None
        except (OSError,ValueError):epoch_unreadable=True
        gate='intentional-pending' if epoch_unreadable and src in self.lensPending else lens_motion_gate(epoch,reg,stamp) if epoch and epoch.get('source')==src else None
        if epoch is None:epoch={}
        prior=self.motion.get(src,{})
        if not prior:
            try:prior=json.loads((self.base/f'{src}-motion-state.json').read_text())
            except (OSError,ValueError):pass
        if gate=='intentional-pending':
            self.lensPending[src]=epoch.get('epoch');self.last.pop(src,None);self.streak[src]=0
            # A prior genuine mount movement is durable; deliberate lens states do not create one.
            moved=prior.get('priorMountNeedsRelocalization',False) if prior.get('lensIntentional') else prior.get('needsRelocalization',False)
            result={'status':'lens-transition','matches':0,'needsRelocalization':bool(moved),'priorMountNeedsRelocalization':bool(moved),'observedAt':stamp,'reference':refpath.name,'registrationGeneration':gen,'consecutiveMoved':0,'lensIntentional':True,'lensEpoch':epoch.get('epoch'),'lensEvidence':'awaiting validated optical registration'}
            if moved and prior.get('moveKeyframe'):result['moveKeyframe']=prior['moveKeyframe']
            return self.publish(src,result)
        if src in self.lensPending and gate is None:
            self.lensPending.pop(src,None);self.last.pop(src,None);self.motion.pop(src,None);self.streak[src]=0;s=None
        if gate is None and s and now-s[0]<.8:return self.motion.get(src,{})
        current=self.features(frame,boxes)
        changed=self.generation.get(src)!=gen
        if changed:
            self.generation[src]=gen; self.motion.pop(src,None); self.streak[src]=0; s=None
        if s is None:
            old=cv2.imread(str(refpath),cv2.IMREAD_COLOR);ref=self.features(cv2.cvtColor(old,cv2.COLOR_BGR2RGB)) if old is not None else current
            self.last[src]=(now,ref);self.streak[src]=0
        else:ref=s[1];self.last[src]=(now,ref)
        result=self.compare(ref,current);prior=self.motion.get(src,{})
        if gate=='verified-old':
            self.lensPending[src]=epoch.get('epoch');self.streak[src]=0
            moved=prior.get('priorMountNeedsRelocalization',False) if prior.get('lensIntentional') else prior.get('needsRelocalization',False)
            result.update({'status':'stable' if result.get('status')=='stable' else 'lens-transition','needsRelocalization':bool(moved),'priorMountNeedsRelocalization':bool(moved),'observedAt':stamp,'reference':refpath.name,'registrationGeneration':gen,'consecutiveMoved':0,'lensIntentional':True,'lensEpoch':epoch.get('epoch'),'lensEvidence':'verified old optical frame timestamp ceiling'})
            if moved and prior.get('moveKeyframe'):result['moveKeyframe']=prior['moveKeyframe']
            return self.publish(src,result)
        self.streak[src]=self.streak[src]+1 if result['status']=='moved' else 0
        # Once moved, keep reporting stale calibration until a real calibration explicitly acknowledges it.
        moved=prior.get('needsRelocalization',False) or self.streak[src]>=2
        marker=self.base/f'{src}-motion-state.json'
        if not prior and not changed and marker.exists():
            try:moved=moved or json.loads(marker.read_text()).get('needsRelocalization',False)
            except (OSError,ValueError):pass
        result.update({'needsRelocalization':moved,'observedAt':stamp,'reference':refpath.name,'registrationGeneration':gen,'consecutiveMoved':self.streak[src]})
        if self.streak[src]==2:
            key=f'{src}-move-{int(time.time())}.jpg';cv2.imwrite(str(self.base/key),cv2.cvtColor(frame,cv2.COLOR_RGB2BGR));result['moveKeyframe']=key
        elif moved and prior.get('moveKeyframe'):result['moveKeyframe']=prior['moveKeyframe']
        return self.publish(src,result)
    def publish(self,src,result):
        marker=self.base/f'{src}-motion-state.json';self.motion[src]=result;tmp=marker.with_suffix('.tmp')
        try:
            tmp.write_text(json.dumps(result))
            for _ in range(3):
                try:tmp.replace(marker);break
                except PermissionError:time.sleep(.01)
        except OSError:pass
        return result





