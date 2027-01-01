"""Time-aware floor-plane Kalman position and motion priors; no invented joint observations."""
import math,datetime as dt
import numpy as np
from scipy.optimize import linear_sum_assignment
try:
    from .camera_lens import uses_shared_projection,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv
except ImportError:
    from camera_lens import uses_shared_projection,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv

from joint_filter import JointFilter
from source_motion_evidence import SourceMotionEvidence

def iso(t):return dt.datetime.fromtimestamp(float(t),dt.timezone.utc).isoformat()
def ts(o):return dt.datetime.fromisoformat(o['observedAt']).timestamp()
def aliases(o):return set(o.get('_sensorTracks',()))|({o['_sensorTrack']} if o.get('_sensorTrack') is not None else set())
def evidence(o):return o.get('_evidence',(o['observationId'],))
def pos(o):return np.array(o['position'],float)[[0,2]]
def quality_sigma(o):
    rig=o.get('rigPose') or {};space=rig.get('space','')
    if 'two-view' in space:return float(np.clip(.10+.014*rig.get('medianReprojectionPx',10),.13,.42))
    if 'single-view' in space:return .55 if o.get('partialLocalization') else .42
    return .70

def segment_hit(a,b,c,d):
    def cross(u,v):return float(u[0]*v[1]-u[1]*v[0])
    r=b-a;s=d-c;den=cross(r,s)
    if abs(den)<1e-8:return None
    t=cross(c-a,s)/den;u=cross(c-a,r)/den
    # Endpoint ambiguity and uncertainty near an unmeasured opening are not hard walls.
    return t if .02<t<1 and .015<u<.985 else None

def bounded_prediction(start,end,walls):
    hits=[t for a,b in walls if (t:=segment_hit(start,end,a,b)) is not None]
    if not hits:return end,False
    dist=np.linalg.norm(end-start);fraction=max(0,min(hits)-.12/max(dist,1e-6));return start+(end-start)*fraction,True

def source_observation(o,source,info):
    """Independent accepted one-camera measurement from original fusion input; never blended geometry."""
    ids=[k for k in aliases(o) if k[0]==source]
    if not ids or not info.get('registrationMatched') or not info.get('rigPose') or not info.get('pose') or not info.get('position') or not info.get('observedAt'):return None
    if 'single-view' not in info['rigPose'].get('space',''):return None
    return {'position':info['position'],'observedAt':info['observedAt'],'source':source,'observationId':info['observationId'],'quality':info.get('quality','independent single-view fallback; provisional depth'),'footLandmarks':info.get('footLandmarks'),'rigPose':info['rigPose'],'partialLocalization':bool(info.get('partialLocalization',True)),'_horizontal':bool(info.get('horizontal',o.get('_horizontal'))),'_sensorTrack':ids[0],'_sensorTracks':tuple(ids),'_evidence':(info['observationId'],),'_sourceEvidence':{source:info},'_registrationMatched':True,'associationFallback':'independent-current-source'}

def fresh_alias(t,key,now):
    return now-max(t['sensorAliases'].get(key,-1e9),t.get('presenceAliases',{}).get(key,-1e9))<=2.3

class MotionTrackFilter:
    def __init__(self):self.tracks={};self.serial=1;self.run_id=None;self.walls=[];self.normal=np.array([0.,1.,0.]);self.offset=0.;self.scale=1.94;self.rejected=0;self.beliefs=[];self.continuity={'sourceFallbackAssociations':0,'independentSourceRetained':0,'invalidSourceRetired':0,'dormantAliasHeld':0,'aliasOwnerConflictBlocked':0,'ambiguousFusedSingleAssociation':0}
    def configure(self,normal,offset,scale,walls):
        self.normal=np.array(normal,float);self.offset=float(offset);self.scale=float(scale) if scale and np.isfinite(scale) else 1.94;self.walls=[(np.array(a,float)[[0,2]],np.array(b,float)[[0,2]]) for a,b in walls]
    def ground(self,xz):
        x,z=xz;return [float(x),float((-self.offset-self.normal[0]*x-self.normal[2]*z)/self.normal[1]),float(z)]
    def predict(self,t,when,constrain=True):
        elapsed=max(0.,min(2.6,when-t['stamp']));x=t['x'];P=t['P'];I=np.eye(2);F=np.block([[I,elapsed*I],[np.zeros((2,2)),I]]);G=np.vstack([.5*elapsed**2*I,elapsed*I]);Q=G@G.T*(2.8*self.scale)**2;variance=F@P@F.T+Q;pred=F@x;wall=False
        if constrain:
            pred[:2],wall=bounded_prediction(x[:2],pred[:2],self.walls)
            if wall:pred[2:]=0.;variance[:2,:2]+=.15*np.eye(2)
        return pred,variance,wall
    def gate(self,t,o,now):
        stamp=ts(o);q=pos(o);sig=quality_sigma(o);pred,P,wall=self.predict(t,stamp);delta=q-pred[:2];S=P[:2,:2]+np.eye(2)*sig**2;dist=float(np.linalg.norm(q-t['x'][:2]));elapsed=max(.035,stamp-t['stamp']);hard=3.8*self.scale*min(elapsed,2.5)+.24+2.2*sig
        mahal=float(delta@np.linalg.solve(S,delta));same=bool(aliases(o)&{key for key in t['sensorAliases'] if fresh_alias(t,key,now)})
        # Even a trusted source-local ID cannot override a physically impossible jump.
        raw_delta=float(np.linalg.norm(q-pos(t['pose'])));raw_allow=3.4*self.scale*min(elapsed,2.5)+min(.65,1.4*math.hypot(sig,quality_sigma(t['pose'])))
        ok=dist<=hard and raw_delta<=raw_allow and mahal<=11.83
        # Reliable new observations may establish a doorway; do not declare unobserved portals closed.
        crossing=any(segment_hit(t['x'][:2],q,a,b) is not None for a,b in self.walls)
        if crossing and sig>=.55 and dist>.55:ok=False
        return ((mahal+.1*dist)*(.30 if same else 1.) + (1.5 if crossing else 0.)) if ok else 1e6,same,dist,mahal
    def _make(self,o,now):
        q=pos(o);sig=quality_sigma(o);t={'id':f'person-{self.serial}','x':np.r_[q,0.,0.],'P':np.diag([sig**2,sig**2,(1.3*self.scale)**2,(1.3*self.scale)**2]),'stamp':ts(o),'first':now,'last':now,'hits':0,'lastEvidence':None,'confirmed':False,'sensorAliases':{},'presenceAliases':{},'sourceEvidence':{},'jointFilter':JointFilter(),'imageMotion':SourceMotionEvidence(),'pose':o};self.serial+=1;self.tracks[t['id']]=t;return t
    def add(self,t,o,now):
        ev=evidence(o);stamp=ts(o);fresh=ev!=t['lastEvidence'] and stamp>=t['stamp']-.04
        if not fresh:return
        if t['hits']:
            if stamp>=t['stamp']:
                x,P,_=self.predict(t,stamp,constrain=False);R=np.eye(2)*quality_sigma(o)**2;H=np.c_[np.eye(2),np.zeros((2,2))];K=np.linalg.solve(H@P@H.T+R,H@P).T;t['x']=x+K@(pos(o)-H@x);I=np.eye(4)-K@H;t['P']=I@P@I.T+K@R@K.T;t['stamp']=stamp
                speed=np.linalg.norm(t['x'][2:]);limit=3.0*self.scale
                if speed>limit:t['x'][2:]*=limit/speed
        if now-t['last']>.65 and not t['confirmed']:t['hits']=0;t['first']=now
        t['hits']+=1;t['lastEvidence']=ev;t['last']=now;t['pose']=o;t.pop('poseInvalid',None)
        t['jointFilter'].update(o.get('rigPose'))
        rig=o.get('rigPose') or {};strong='two-view' in rig.get('space','');need=5 if o.get('_horizontal') else 2 if rig else 3
        if strong or t['hits']>=need or (o.get('_sensorTrack') is not None and rig.get('matchedJoints',0)>=9 and not o.get('_horizontal')):t['confirmed']=True
        t['sensorAliases']={k:v for k,v in t['sensorAliases'].items() if fresh_alias(t,k,now)};t['sensorAliases'].update({key:now for key in aliases(o)});t['presenceAliases'].update({key:stamp for key in aliases(o)})
        for source,info in o.get('_sourceEvidence',{}).items():
            if info.get('registrationMatched') and info.get('rigPose') and info.get('pose'):
                t['sourceEvidence'][source]=info
                a=[k for k in aliases(o) if k[0]==source]
                if len(a)==1:t['imageMotion'].add(source,info,a[0])
    def invalidate_sources(self,invalid_sources,now):
        """Remove invalid geometry and aliases; preserve independent actual valid-source continuity."""
        at=now.timestamp()
        for tid,t in list(self.tracks.items()):
            o=t['pose'];history=set(t['sourceEvidence']);present=set(o.get('sources',[]))|{o.get('source')};affected=(history|present)&invalid_sources
            if not affected:continue
            t['imageMotion'].remove(invalid_sources)
            remaining={src:info for src,info in t['sourceEvidence'].items() if src not in invalid_sources and info.get('registrationMatched')}
            # Build independent fallback before invalid aliases are removed.
            choices=[source_observation(o,src,info) for src,info in remaining.items() if info.get('observedAt') and at-ts(info)<=1.0];choices=[q for q in choices if q is not None]
            t['sourceEvidence']=remaining;t['sensorAliases']={k:v for k,v in t['sensorAliases'].items() if k[0] not in invalid_sources};t['presenceAliases']={k:v for k,v in t.get('presenceAliases',{}).items() if k[0] not in invalid_sources}
            if not present&invalid_sources:
                self.continuity['independentSourceRetained']+=1;continue
            # Single-view geometry computed by still-valid primary camera remains valid; only association metadata is pruned.
            if o.get('source') not in invalid_sources and 'two-view' not in (o.get('rigPose') or {}).get('space',''):
                o={**o};o.pop('sources',None);o['_sensorTracks']=tuple(k for k in aliases(o) if k[0] not in invalid_sources);o['_evidence']=(o['observationId'],);o['_sourceEvidence']=remaining;t['pose']=o;t['lastEvidence']=o['_evidence'];self.continuity['independentSourceRetained']+=1;continue
            if not choices or not t['sensorAliases']:
                self.tracks.pop(tid,None);self.continuity['invalidSourceRetired']+=1;continue
            q=max(choices,key=lambda x:ts(x));sig=quality_sigma(q);t['pose']=q;t['x']=np.r_[pos(q),0.,0.];t['P']=np.diag([sig**2,sig**2,(1.3*self.scale)**2,(1.3*self.scale)**2]);t['stamp']=ts(q);t['last']=min(at,t['stamp']);t['lastEvidence']=None;t['jointFilter']=JointFilter();t['poseInvalid']=True;self.continuity['independentSourceRetained']+=1

    def update(self,obs,now,source_aliases=None):
        now=now.timestamp();self.rejected=0;accepted=[];source_aliases=source_aliases or {};owners={}
        for t in self.tracks.values():
            if t['confirmed']:
                for k in t['sensorAliases']:owners.setdefault(k,[]).append(t['id'])
        for t in self.tracks.values():
            for k,stamp in source_aliases.items():
                old=t.get('presenceAliases',{}).get(k,t['sensorAliases'].get(k,-1e9))
                if k in t['sensorAliases'] and len(owners.get(k,[]))==1 and owners[k][0]==t['id'] and -0.05<=now-stamp<=.45 and -0.05<=stamp-old<=1.5:
                    t['presenceAliases'][k]=max(old,stamp)
        def dormant(t):return t['confirmed'] and now-t['stamp']<=4.5 and any(k in t['sensorAliases'] and len(owners.get(k,[]))==1 and now-v<=.45 for k,v in t.get('presenceAliases',{}).items())
        existing=[t for t in self.tracks.values() if now-t['stamp']<=2.4 or dormant(t)];self.continuity['dormantAliasHeld']+=sum(now-t['stamp']>2.4 for t in existing);self.tracks={t['id']:t for t in existing}
        owners_all={}
        for t in existing:
            for k in t['sensorAliases']:
                if fresh_alias(t,k,now):owners_all.setdefault(k,set()).add(t['id'])
        def claim(o):return set().union(*(owners_all.get(k,set()) for k in aliases(o)))
        # One fused camera pair is one ambiguous observation; do not split it into two public bodies.
        # If two already-established aliases conflict, only independently supported source geometry may associate,
        # and Hungarian assignment selects at most one. The unused claim remains a separate private belief.
        claims=[claim(o) for o in obs];self.continuity['ambiguousFusedSingleAssociation']+=sum(len(c)>1 for c in claims);cost=np.full((len(existing),len(obs)),1e6);blocked={j for j,c in enumerate(claims) if c};chosen={}
        for i,t in enumerate(existing):
            for j,o in enumerate(obs):
                if claims[j] and t['id'] not in claims[j]:self.continuity['aliasOwnerConflictBlocked']+=1;continue
                if len(claims[j])>1:q=1e6;same=True;candidate=o
                else:q,same,dist,mahal=self.gate(t,o,now);candidate=o
                # Never loosen physical gates. If fused position fails, try actual independent source-local geometry.
                if same and q>=1e6:
                    for src,info in o.get('_sourceEvidence',{}).items():
                        alt=source_observation(o,src,info)
                        if alt is None or now-ts(alt)>.65 or (len(claims[j])>1 and claim(alt)!={t['id']}):continue
                        c,shared,_,_=self.gate(t,alt,now)
                        if shared and c<q:q=c;candidate=alt
                if now-t['stamp']>2.4 and (not same or not dormant(t)):q=1e6
                cost[i,j]=q;chosen[i,j]=candidate
                if same and q>=1e6 and t['confirmed'] and (now-t['stamp']<2.4 or dormant(t)):blocked.add(j)
        assigned=set();used=set()
        if existing and obs:
            rr,cc=linear_sum_assignment(cost)
            for i,j in zip(rr,cc):
                if cost[i,j]>=1e6:continue
                candidate=chosen[i,j];self.continuity['sourceFallbackAssociations']+=candidate is not obs[j];self.add(existing[i],candidate,now);assigned.add(j);used.add(existing[i]['id'])
        for j,o in enumerate(obs):
            if j in assigned:continue
            if j in blocked:self.rejected+=1;continue
            # An unmatched candidate cannot immediately replace a recently observed body under the same alias.
            t=self._make(o,now);self.add(t,o,now);used.add(t['id'])
        self.beliefs=[]
        for tid,t in list(self.tracks.items()):
            age=max(0.,now-t['stamp']);lastAge=max(0.,now-t['last']);
            if age>2.4:
                if not dormant(t):self.tracks.pop(tid)
                continue
            if not t['confirmed'] or t.get('poseInvalid'):continue
            pred,P,wall=self.predict(t,now+.12);score=float((.72+.26*(1-math.exp(-t['hits']/3)))*math.exp(-age/1.45));seen=tid in used and age<=.28
            jointBeliefs=t['jointFilter'].beliefs(now)
            self.beliefs.append({'jointBeliefs':jointBeliefs,'trackId':tid,'trackRunId':self.run_id,'state':'observed' if seen else 'predicted','observedAt':iso(t['stamp']),'predictedAt':iso(now+.12),'position':self.ground(pred[:2]),'covarianceXZ':P[:2,:2].tolist(),'velocityXZ':pred[2:].tolist(),'velocityCovarianceXZ':P[2:,2:].tolist(),'velocityMahalanobisSquared':float(pred[2:]@np.linalg.solve(P[2:,2:]+np.eye(2)*1e-9,pred[2:])),'velocityUncertaintyNote':'Kalman model covariance; not independently calibrated confidence','imageMotionEvidence':t['imageMotion'].summary(now),'existenceScore':score,'evidenceAgeMs':round(age*1000,1),'predictionHorizonMs':120,'sourceObservationIds':list(t['lastEvidence'] or ()),'method':'constant-velocity Kalman; measured-wall constrained prediction','wallConstrained':wall,'beliefScoreCalibration':'heuristic survival prior; not measured probability'})
            # Only accepted real observation geometry appears as a skeleton. Last-evidence hold is not a new observation.
            if age>1.65 or lastAge>.65 or (used and tid not in used):continue
            # When fresh observed tracks exist, missed tracks remain separate uncertain beliefs.
            # Do not count/draw an extra last-seen skeleton as a second current observation.
            o={k:v for k,v in t['pose'].items() if not k.startswith('_')};o['trackId']=tid;o['trackRunId']=self.run_id;o['trackAgeSeconds']=round(now-t['first'],2);o['confirmed']=True;o['missedSeconds']=round(lastAge,2);o['observationState']='observed' if seen else 'last-observed';o['jointBeliefs']=jointBeliefs
            if o.get('rigPose') and t['jointFilter'].latest:o['rigPose']={**o['rigPose'],**t['jointFilter'].latest}
            accepted.append(o)
        return accepted

def camera_pixel(point,cam,B,reference_x):
    R=np.array(cam['R_world_to_camera']);C=np.array(cam['position_display']);v=(np.array(point)-C)@B.T@R.T
    if v[2]<=.06:return None
    if uses_shared_projection(cam):return pixel_one(v,cam)
    clean=v[:2]/v[2];l=np.linalg.norm(clean);theta=np.arctan(l);rad=theta+cam['k']*theta**3;norm=clean*rad/max(l,1e-9);pixel=norm*cam['f'];sx=cam.get('stretch',0);target=pixel[0]/960
    if sx>1e-8:
        roots=np.roots([sx,0,-1,target]);choices=[float(x.real) for x in roots if abs(x.imag)<1e-7 and abs(x.real)<=1.02]
        if not choices:return None
        raw=min(choices,key=lambda x:abs(x-(reference_x*1920-cam['cx'])/960))*960
    else:raw=pixel[0]
    return np.array([(raw+cam['cx'])/1920,(pixel[1]+cam['cy'])/1080])

def roi_payload(filter,now,cameras,B):
    now=now.timestamp();sources={src:{'observedAt':iso(now),'registrationGeneration':cam.get('registeredAt'),'rois':[]} for src,cam in cameras.items()};
    for t in filter.tracks.values():
        if not t['confirmed'] or t['hits']<3 or now-t['stamp']>1.2:continue
        pred,P,wall=filter.predict(t,now+.12);sigma=float(np.sqrt(max(np.linalg.eigvalsh(P[:2,:2]))));
        if sigma>1.5:continue
        for src,info in t['sourceEvidence'].items():
            cam=cameras.get(src)
            if not cam or info.get('registrationGeneration')!=cam.get('registeredAt'):continue
            at=dt.datetime.fromisoformat(info['observedAt']).timestamp();age=now-at
            if not 0<=age<=1.2:continue
            good=[(l['x'],l['y']) for l in info['pose'] if min(l.get('presence') or 0,l.get('visibility') or 0)>=.5 and 0<=l['x']<=1 and 0<=l['y']<=1]
            rig=info.get('rigPose') or {};pelvis=(rig.get('joints') or {}).get('pelvis')
            if len(good)<7 or pelvis is None or not rig.get('space','').startswith('room-absolute,'):continue
            a=np.array(good);lo=a.min(0);hi=a.max(0);size=hi-lo
            if min(size)<.025:continue
            old=camera_pixel(pelvis,cam,B,float((lo[0]+hi[0])/2));deltaGround=np.array(filter.ground(pred[:2]))-np.array(info['position']);new=camera_pixel(np.array(pelvis)+deltaGround,cam,B,float((lo[0]+hi[0])/2))
            if old is None or new is None:continue
            shift=new-old; center=(lo+hi)*.5+shift
            if not (0<=center[0]<=1 and 0<=center[1]<=1):continue
            # Uncertainty expands an observed box, not creates a new person or changes detector thresholds.
            margin=np.minimum([.15,.18],size*.16+np.array([.035,.035])+min(.09,sigma*.045));box=np.r_[np.maximum(0,lo+shift-margin),np.minimum(1,hi+shift+margin)]
            if box[2]-box[0]>.70 or box[3]-box[1]>.95 or min(box[2:]-box[:2])<.04:continue
            confidence=float(np.clip((.76+.20*(1-math.exp(-t['hits']/3)))*math.exp(-age/1.3)*math.exp(-sigma*.24),0,1));
            if confidence<.34:continue
            sources[src]['rois'].append({'trackId':t['id'],'boxNormalized':box.tolist(),'confidence':confidence,'predictionHorizonMs':120,'evidenceAgeMs':round(age*1000,1),'sourceObservationId':info['observationId'],'method':'motion-prior-projected-observed-box','wallConstrained':wall})
    return {'schema':1,'generatedAt':iso(now),'timeBasis':'receiver_arrival','sources':sources}



