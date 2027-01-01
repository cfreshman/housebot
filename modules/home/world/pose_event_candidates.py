"""Read-only deterministic event candidate sidecar. Numeric measured pose receipts only."""
from __future__ import annotations
import argparse,collections,datetime as dt,hashlib,json,math,os,pathlib,time
SOURCES=('living','kitchen')
def stamp(v):
    try:return dt.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
    except (TypeError,ValueError,AttributeError):return None
def iso(t):return dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat()
def read(p):
    try:return json.loads(p.read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):return {}
def stablekey(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:24]
def finite(v):return isinstance(v,(list,tuple)) and len(v)==3 and all(isinstance(x,(int,float)) and math.isfinite(x) for x in v)
def sub(a,b):return tuple(x-y for x,y in zip(a,b))
def norm(a):return math.sqrt(sum(x*x for x in a))
def angle(a,b):
    n=norm(a)*norm(b)
    return math.degrees(math.acos(max(-1,min(1,sum(x*y for x,y in zip(a,b))/n)))) if n>1e-6 else None
def vertical(a):return a[1]/norm(a) if norm(a)>1e-6 else None
def joint(r,n):
    q=(r.get('joints') or {}).get(n);state=(r.get('jointStates') or {}).get(n)
    if isinstance(state,dict):state=state.get('state')
    # Observed or derived-observed only; never use display/filtered/predicted points.
    return q if finite(q) and (not state or state in ('observed','derived-observed') or str(state).startswith('observed-')) else None
def metrics(r):
    pelvis=joint(r,'pelvis');neck=joint(r,'neck') or joint(r,'head')
    if not pelvis or not neck:return None
    torso=sub(neck,pelvis);scale=norm(torso);up=vertical(torso)
    if scale<1e-5 or up is None:return None
    legs=[]
    for s in ('left','right'):
        h,k,a=(joint(r,s+'_leg_'+str(i)) for i in range(3))
        if not all((h,k,a)):return None
        th,sh=sub(h,k),sub(k,a);knee=angle(th,sub(a,k));v,w=vertical(th),vertical(sh)
        if any(x is None for x in (knee,v,w)):return None
        legs.append((v,w,knee))
    stand=up>.68 and all(v>.65 and w>.55 and k>=140 for v,w,k in legs)
    sit=up>.68 and all(abs(v)<.48 and w>.55 and 55<=k<=140 for v,w,k in legs)
    return {'posture':'standing-like' if stand else 'seated-like' if sit else 'unclear','pelvisY':pelvis[1],'torsoScale':scale,'torsoVertical':up,'legs':legs}
def observations(scene,guard,now):
    gt=stamp(guard.get('updatedAt'));st=stamp(scene.get('updatedAt'))
    if gt is None or st is None or not -.5<=now-gt<=2 or not -.5<=now-st<=2:return []
    out=[]
    for t in scene.get('trackedPositions') or []:
        if t.get('confirmed') is not True or t.get('observationState')!='observed' or t.get('missedSeconds',0)!=0:continue
        r=t.get('rigPose') or {};at=stamp(r.get('observedAt'));ids=r.get('sourceObservationIds');gens=r.get('registrationGenerations')
        if not t.get('trackRunId') or not t.get('trackId') or not finite(t.get('position')) or at is None or not -.5<=now-at<=1.8 or r.get('space')!='room-absolute, two-view triangulated' or not isinstance(ids,list) or not isinstance(gens,list) or len(ids)!=2 or len(gens)!=2 or any(x is None for x in ids):continue
        srcs=r.get('sourceRegistration') or dict(zip(SOURCES,gens))
        if any(not guard.get('sources',{}).get(s,{}).get('validForWorldGeometry') or stamp(srcs.get(s))!=stamp(guard['sources'][s].get('registrationGeneration')) or stamp(srcs.get(s)) is None for s in SOURCES):continue
        m=metrics(r)
        if m is None:continue
        out.append({'run':t['trackRunId'],'track':t['trackId'],'at':at,'receiptIds':ids,'generations':srcs,'position':t['position'],'metrics':m})
    return out
class Accumulator:
    def __init__(self):self.tracks={};self.events=collections.deque(maxlen=100);self.counts=collections.Counter()
    def event(self,kind,a,b,detail):
        key=stablekey([kind,a['run'],a['track'],a['generations'],a['receiptIds'],b['receiptIds']])
        e={'id':key,'kind':kind,'status':'candidate','source':'stereo-observed-pose','trackRunId':a['run'],'anonymousTrackId':a['track'],'startAt':iso(a['at']),'endAt':iso(b['at']),'registrationGenerations':a['generations'],'frameReceiptIds':list(dict.fromkeys(a['receiptIds']+b['receiptIds'])),'evidence':detail,'rawRetained':False,'identityVerified':False,'note':'Measured geometric candidate, not a verified personal activity or hook fact.'}
        if not any(q['id']==key for q in self.events):self.events.append(e);self.counts[kind]+=1
    def step(self,rows,now):
        for o in rows:
            key=(o['run'],o['track']);s=self.tracks.get(key);prev=s['last'] if s else None
            if prev and (o['receiptIds']==prev['receiptIds'] or o['at']<=prev['at']):continue
            if not prev or o['at']-prev['at']>1.2 or o['generations']!=prev['generations']:
                s={'last':o,'ring':collections.deque([o],maxlen=30),'stable':None,'candidate':None,'lastMotionEvent':-1e9};self.tracks[key]=s
            else:s['last']=o;s['ring'].append(o)
            self.counts['distinctObservedSamples']+=1
            # Only sustained measured states; ambiguous intervening pose allowed up to 4s,
            # no stale gap allowed. Do not use a single frame to claim a transition.
            p=o['metrics']['posture'];cand=s['candidate']
            if p not in ('standing-like','seated-like'):s['candidate']=None
            else:
                if not cand or cand['posture']!=p:cand={'posture':p,'first':o,'count':1};s['candidate']=cand
                else:cand['count']+=1
                if cand['count']>=3 and o['at']-cand['first']['at']>=.6:
                    prior=s['stable']
                    if prior and prior['metrics']['posture']!=p and 0<o['at']-prior['at']<=4:
                        scale=(prior['metrics']['torsoScale']+o['metrics']['torsoScale'])/2;dy=(o['metrics']['pelvisY']-prior['metrics']['pelvisY'])/scale
                        if (p=='seated-like' and dy<=-.30) or (p=='standing-like' and dy>=.30):
                            self.event('person.seated-transition-candidate' if p=='seated-like' else 'person.standing-transition-candidate',prior,o,{'beforePosture':prior['metrics']['posture'],'afterPosture':p,'pelvisDeltaTorsoLengths':round(dy,3),'sustainedFrames':cand['count']})
                    s['stable']=o
            ring=s['ring']
            while ring and o['at']-ring[0]['at']>3.5:ring.popleft()
            if len(ring)>=4 and 1<=o['at']-ring[0]['at']<=3.5 and o['at']-s['lastMotionEvent']>=4:
                a=ring[0];v=[x['position'] for x in ring];delta=math.hypot(v[-1][0]-v[0][0],v[-1][2]-v[0][2]);legs=[math.hypot(b[0]-a[0],b[2]-a[2]) for a,b in zip(v,v[1:])];scale=sum(x['metrics']['torsoScale'] for x in ring)/len(ring)
                if delta>=1.2*scale and delta/max(sum(legs),1e-6)>=.65 and max(legs)<=1.3*scale:
                    self.event('person.displacement-observed-candidate',a,o,{'horizontalDisplacementTorsoLengths':round(delta/scale,3),'pathEfficiency':round(delta/max(sum(legs),1e-6),3),'distinctObservedSamples':len(ring),'walkNotVerified':True});s['lastMotionEvent']=o['at'];ring.clear();ring.append(o)
        self.tracks={k:s for k,s in self.tracks.items() if now-s['last']['at']<5}
    def output(self):
        return {'schema':1,'state':'candidate-only','asOf':iso(time.time()),'counts':dict(self.counts),'recentCandidates':list(self.events),'rawRetained':False,'ledgerMutated':False,'hooksEnabled':False}
def main():
    p=argparse.ArgumentParser();p.add_argument('--state',required=True,type=pathlib.Path);p.add_argument('--seconds',type=float,default=20);p.add_argument('--output',required=True,type=pathlib.Path);a=p.parse_args();assert 0<a.seconds<=60
    acc=Accumulator();end=time.monotonic()+a.seconds
    while time.monotonic()<end:
        now=time.time();acc.step(observations(read(a.state/'station-room.json'),read(a.state/'camera-registration-validity.json'),now),now);time.sleep(.25)
    d=acc.output();a.output.parent.mkdir(parents=True,exist_ok=True);tmp=a.output.with_suffix('.tmp');tmp.write_text(json.dumps(d,indent=2));os.replace(tmp,a.output);print(json.dumps({k:v for k,v in d.items() if k!='recentCandidates'}))
if __name__=='__main__':main()
