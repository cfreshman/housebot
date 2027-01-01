"""Anonymous multi-person temporal filtering and cross-camera evidence association."""
import numpy as np,datetime as dt
from scipy.optimize import linear_sum_assignment
try:
    from .camera_lens import uses_shared_projection,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv
except ImportError:
    from camera_lens import uses_shared_projection,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv

from stereo_pose import stereo

def ray(landmark,cam,B,R):
    if min(landmark.get('visibility') or 0,landmark.get('presence') or 0)<.5:return None
    x,y=landmark['x'],landmark['y']
    if not (0<=x<=1 and 0<=y<=1):return None
    if uses_shared_projection(cam):
        q=ray_one([x,y],cam)
        if q is None:return None
        q=(R.T@q)@B;return q/np.linalg.norm(q)
    v=np.array([x*1920-cam['cx'],y*1080-cam['cy']])/cam['f'];v[0]*=1-cam.get('stretch',0)*min((v[0]*cam['f']/960)**2,1);rad=np.linalg.norm(v);theta=rad
    for _ in range(8):theta-=(theta+cam['k']*theta**3-rad)/(1+3*cam['k']*theta**2)
    if theta>=1.52:return None
    xy=v*np.tan(theta)/max(rad,1e-8);r=(R.T@np.array([xy[0],xy[1],1.]))@B;return r/np.linalg.norm(r)

def pair_cost(a,b,B):
    pa=np.array(a['position']);pb=np.array(b['position']);dist=float(np.linalg.norm(pa-pb));ta=dt.datetime.fromisoformat(a['observedAt']);tb=dt.datetime.fromisoformat(b['observedAt'])
    if dist>3.0 or abs((ta-tb).total_seconds())>.65:return 1e3,None
    ca=np.array(a['_camera']['position_display']);cb=np.array(b['_camera']['position_display']);ra=np.array(a['_camera']['R_world_to_camera']);rb=np.array(b['_camera']['R_world_to_camera']);errs=[]
    for k in (11,12,13,14,15,16,23,24,25,26,27,28):
        u=ray(a['_pose'][k],a['_camera'],B,ra);v=ray(b['_pose'][k],b['_camera'],B,rb)
        if u is None or v is None:continue
        t=np.linalg.lstsq(np.array([u,-v]).T,cb-ca,rcond=None)[0]
        if min(t)<=0:continue
        errs.append(float(np.linalg.norm(ca+t[0]*u-cb-t[1]*v)))
    if len(errs)<5:return (dist+.4,None) if dist<.75 else (1e3,None)
    err=float(np.median(errs));good=float(np.mean(np.array(errs)<.7))
    if err>.7 or good<.5:return 1e3,None
    return dist*.25+err,{'matchedJoints':len(errs),'medianRaySeparation':err,'crossViewDisagreement':dist}

def aliases(o):
    return set(o.get('_sensorTracks',())) | ({o['_sensorTrack']} if o.get('_sensorTrack') is not None else set())

def fuse(living,kitchen,B,n=None,d=None,lo=None,hi=None,floor_ok=None):
    if not living or not kitchen:return living+kitchen
    costs=np.zeros((len(living),len(kitchen)));stats={}
    for i,a in enumerate(living):
        for j,b in enumerate(kitchen):costs[i,j],stats[i,j]=pair_cost(a,b,B)
    rows,cols=linear_sum_assignment(costs);paired=set();out=[];matched=set()
    for i,j in zip(rows,cols):
        if costs[i,j]>=1e3:continue
        a,b=living[i],kitchen[j];solved=stereo(a,b,B,n,d,lo,hi) if n is not None else None
        if solved and floor_ok is not None and not floor_ok(solved['position']):solved=None
        # A matched person is not necessarily a triangulated skeleton. Keep one source's
        # actual ray-aligned fallback, rather than mislabelling a blended position as stereo.
        o=a if solved else max((a,b),key=lambda x:((x.get('rigPose') or {}).get('matchedJoints',0),x['observedAt']))
        sensorAliases=tuple(aliases(a)|aliases(b));evidence=(a['observationId'],b['observationId']);sourceEvidence={**a.get('_sourceEvidence',{}),**b.get('_sourceEvidence',{})}
        if solved:o.update(solved);o['observedAt']=solved['rigPose']['observedAt']
        o['sources']=['living','kitchen'];o['_evidence']=evidence;o['_sensorTracks']=sensorAliases;o['_sourceEvidence']=sourceEvidence;o.update(stats[i,j] or {});paired.add(i);matched.add(j);out.append(o)
    out.extend(a for i,a in enumerate(living) if i not in paired);out.extend(b for i,b in enumerate(kitchen) if i not in matched);return out

def plausible(world,rig):
    if len(world)!=33 or rig is None:return False,False
    a=np.array([[l['x'],l['y'],l['z']] for l in world]);p=(a[23]+a[24])/2;s=(a[11]+a[12])/2;torso=np.linalg.norm(s-p);shoulders=np.linalg.norm(a[11]-a[12]);head=np.linalg.norm(a[0]-p)
    if not np.isfinite(a).all() or not .20<torso<.80 or not .12<shoulders<.60 or not .28<head<1.1:return False,False
    if not .3<shoulders/torso<1.3:return False,False
    j=rig.get('joints',{});vertical=abs(j.get('neck',[0,0,0])[1])/(torso+1e-6);horizontal=vertical<.38
    return True,horizontal

class TrackFilter:
    def __init__(self):self.tracks={};self.serial=1
    def update(self,obs,now):
        now=now.timestamp();accepted=[];existing=list(self.tracks.values());cost=np.full((len(existing),len(obs)),1e3)
        for i,t in enumerate(existing):
            age=now-t['last'];pred=np.array(t['position'])+np.array(t['velocity'])*min(age,.25)
            for j,o in enumerate(obs):
                delta=float(np.linalg.norm(pred-np.array(o['position'])));gate=min(2.0,.65+4*max(age,.15));same=bool(aliases(o)&{key for key,stamp in t.get('sensorAliases',{}).items() if now-stamp<=1.1});cost[i,j]=(min(delta,gate)*.2 if same else delta) if same or delta<gate else 1e3
        assigned=set();used=set()
        if existing and obs:
            rr,cc=linear_sum_assignment(cost)
            for i,j in zip(rr,cc):
                if cost[i,j]>=1e3:continue
                t=existing[i];o=obs[j];self.add(t,o,now);assigned.add(j);used.add(t['id'])
        for j,o in enumerate(obs):
            if j in assigned:continue
            t={'id':f'person-{self.serial}','position':o['position'],'velocity':[0,0,0],'last':now,'first':now,'hits':0,'lastEvidence':None,'confirmed':False,'pose':o};self.serial+=1;self.tracks[t['id']]=t;self.add(t,o,now);used.add(t['id'])
        for tid,t in list(self.tracks.items()):
            age=now-t['last']
            if age>1.1:self.tracks.pop(tid);continue
            if not t['confirmed'] or age>.65:continue
            o={k:v for k,v in t['pose'].items() if not k.startswith('_')};o['position']=o['position'] if (o.get('rigPose') or {}).get('space','').startswith('room-absolute,') else t['position'];o['trackId']=tid;o['trackAgeSeconds']=round(now-t['first'],2);o['confirmed']=True;o['missedSeconds']=round(age,2);accepted.append(o)
        return accepted
    def add(self,t,o,now):
        evidence=o.get('_evidence',(o['observationId'],));fresh=evidence!=t['lastEvidence'];old=np.array(t['position']);cur=np.array(o['position']);dt0=max(now-t['last'],.15)
        if fresh:
            if not t['confirmed'] and now-t['last']>.32:t['hits']=0;t['first']=now
            t['hits']+=1;t['lastEvidence']=evidence;vel=(cur-old)/dt0;speed=np.linalg.norm(vel);vel=vel*min(1,6/max(speed,1e-8));t['velocity']=(np.array(t['velocity'])*.5+vel*.5).tolist();same=o.get('_sensorTrack') is not None and o.get('_sensorTrack')==t['pose'].get('_sensorTrack');weight=.35 if same and o.get('partialLocalization') and np.linalg.norm(cur-old)>.5 else .8;t['position']=(old*(1-weight)+cur*weight).tolist();t['last']=now
        # Dual-view evidence can confirm immediately; new unsupported horizontal configurations need persistence.
        need=5 if o.get('_horizontal') else 2
        if len(o.get('sources',[]))==2 or t['hits']>=need or (o.get('_sensorTrack') is not None and not o.get('_horizontal')):t['confirmed']=True
        if fresh:
            t['sensorAliases']={key:stamp for key,stamp in t.get('sensorAliases',{}).items() if now-stamp<=1.1};t['sensorAliases'].update({key:now for key in aliases(o)})
            before=(t['pose'].get('rigPose') or {}).get('joints',{});rig=o.get('rigPose')
            if rig and before and not rig.get('space','').startswith('room-absolute,') and t['pose'].get('source')==o.get('source'):
                rig['joints']={k:(np.array(v)*.8+np.array(before.get(k,v))*.2).tolist() for k,v in rig['joints'].items()}
            t['pose']=o

