"""Independent continuous common-frame direct multi-view inference lane.
Consumes existing live sampled snapshots + exact calibration + packet-PTS witnesses.
Never opens a camera, drives a display, or treats receipt time as optical exposure.
"""
import argparse,collections,contextlib,datetime as dt,hashlib,json,math,pathlib,sqlite3,sys,time
from fractions import Fraction
ROOT=pathlib.Path(__file__).resolve().parent;HOUSE=ROOT.parent.parent
sys.path[:0]=[str(HOUSE/'src/housebot/perception'),str(ROOT/'actual-pair')]
import numpy as np,cv2
from frame_witness_cache import FrameWitnessCache
from shadow_evidence_native_candidate import common_room,source_registry,read,live_envelope,read_pose_exact
from shadow_pose_native_candidate import exact_frame,geometry_ok,observed_2d,crop_boxes,roi_rectified,source_comparator,frame_receipt,OFFICIAL_SCORE
from joint_pose_geometry import camera_configuration_key,rectifier,rectify,project_result
from native_roi_ring import read_native,request_native
from joint_pose_pipeline import FasterVoxelPoseBackend
cv2.setNumThreads(1)
def exact_packet_witness(e,packet_clock):
    c=e.get('captureClock')or{}
    if c.get('transportEpoch')!=packet_clock.get('sourceEpoch') or not c.get('decoderEpoch'):return None
    try:
        p=Fraction(c['sourcePts']*c['sourceTimebaseNumerator']*90000,c['sourceTimebaseDenominator'])
        if p.denominator!=1:return None
        matches=[r for r in packet_clock.get('videoPTS',[])if r.get('pts90k')==int(p)%(2**33)]
        if len(matches)!=1:return None
        r=matches[0];mono=r['arrivalMonoNs'];decoded=c['decodedArrivalMonotonicNs']
        if type(mono)is not int or type(decoded)is not int or mono>decoded:return None
        return {'packetMonoNs':mono,'packetUtcNs':r['arrivalUtcNs'],'sourcePts90k':int(p),'sourceEpoch':c['transportEpoch'],'decoderEpoch':c['decoderEpoch'],'packetToDecodeMs':(decoded-mono)/1e6,'basis':'exact source PTS matched same-source packet receiver; optical exposure unknown'}
    except (TypeError,ValueError,KeyError,ZeroDivisionError):return None
def epoch(e):
    c=e.get('captureClock')or{};g=e['geometry'];return (c.get('transportEpoch'),c.get('decoderEpoch'),g.get('registrationGeneration'),g.get('registrationSha256'),g.get('lensEpoch'),g.get('mapTransformSha256'))
class RollingCommonFrames:
    def __init__(self,capacity=16,age_s=8.):
        self.frames={};self.epochs={};self.capacity=capacity;self.age_ns=int(age_s*1e9);self.last_bundle=None
    def offer(self,e,w,now_ns):
        if not(w and geometry_ok(e) and exact_frame(e)):return False
        s=e['source'];k=epoch(e)
        if k!=self.epochs.get(s):self.frames[s]=collections.OrderedDict();self.epochs[s]=k
        f=self.frames[s];key=e['frameSha256']
        if now_ns-w['packetMonoNs']>self.age_ns:return False
        if key in f:
            # Allow late exact 2D comparator attachment for ROI without changing frame/clock.
            old=f[key][0]
            if not e.get('observed2d'):e={**e,'observed2d':old.get('observed2d')}
            if not e.get('nativeFrame') and old.get('nativeFrame') is not None:e={**e,'nativeFrame':old['nativeFrame']}
        f[key]=(e,w);self.prune(now_ns)
        while len(f)>self.capacity:f.popitem(last=False)
        return True
    def prune(self,now_ns):
        for s,f in self.frames.items():
            for k,(e,w) in list(f.items()):
                if now_ns-w['packetMonoNs']>self.age_ns:f.pop(k)
    def invalidate(self,source):self.frames.pop(source,None);self.epochs.pop(source,None)
    def select(self,now_ns,packet_max_skew_s=.150,relative_clock=None):
        self.prune(now_ns);rows=[r for f in self.frames.values()for r in f.values()]
        # Source clock adapter may provide a current independently measured relative
        # optical mapping. It is never invented from packet timing.
        def stamp(e,w):
            x=relative_clock(e,w) if relative_clock else None
            if x is not None:
                t,u=x
                if math.isfinite(t) and math.isfinite(u) and u>=0:return (t,u,True)
            return (w['packetMonoNs']/1e9,0.,False)
        best=None;rank=None
        for e,w in rows:
            t,u,physical=stamp(e,w);limit=.050 if physical else packet_max_skew_s;group=e['geometry']['mapTransformSha256'];chosen=[]
            for s,f in sorted(self.frames.items()):
                hits=[]
                for q,x in f.values():
                    v,z,px=stamp(q,x)
                    if px!=physical or q['geometry']['mapTransformSha256']!=group or abs(v-t)+z+u>limit:continue
                    hits.append((abs(v-t)+z,q,x,v,z))
                if hits:
                    _,q,x,v,z=min(hits,key=lambda a:a[0]);chosen.append((q,x,v,z))
            # Require every pair, not just each frame near the anchor. Prefer
            # freshest oldest timestamp among valid multi-view bundles.
            chosen.sort(key=lambda z:z[2],reverse=True);kept=[]
            for z in chosen:
                if all(abs(z[2]-j[2])+z[3]+j[3]<=limit for j in kept):kept.append(z)
            if len(kept)<2:continue
            newest=min(z[2]for z in kept);spread=max(z[2]for z in kept)-newest
            score=(physical,newest,len(kept),-spread)
            if rank is None or score>rank:best=(kept,physical,newest,spread);rank=score
        if best is None:return None
        kept,physical,newest,spread=best;kept.sort(key=lambda z:z[0]['source'])
        key=tuple((z[0]['source'],z[0]['frameSha256'])for z in kept)
        return {'frames':[z[0]for z in kept],'packetWitnesses':[z[1]for z in kept],'physicalClockQualified':physical,'commonNewestSeconds':newest,'skewSeconds':spread,'identity':key,'uncertaintySeconds':max(z[3] for z in kept)if physical else None}
class LiveCollector:
    def __init__(self,state,sources):
        self.state=state;self.sources=sources;self.caches={s:FrameWitnessCache(s)for s in sources};self.db=sqlite3.connect((state/'observations.sqlite').as_uri()+'?mode=ro',uri=True,timeout=.2);self.db.execute('PRAGMA query_only=ON');self.basis,self.room,self.mapsha=common_room(state);self.held={};self.last_lease={};self.latest2d={}
    def tick(self,buffer):
        state=self.state;now=time.time();mono=time.monotonic_ns();authority=read(state/'camera-calibration-status.json')
        # Calibration/map revision changes invalidate all buffered evidence. The worker
        # stays independent of display and never re-registers cameras.
        basis,room,mapsha=common_room(state)
        if mapsha!=self.mapsha:
            for source in self.sources:buffer.invalidate(source)
            self.held.clear();self.basis=basis;self.room=room;self.mapsha=mapsha
        for s in self.sources:
            cache=self.caches[s];w=authority.get('sources',{}).get(s,{})
            try:
                cache.capture(state/'segmentation-input'/f'{s}.json',state/'segmentation-input'/f'{s}.jpg',now)
                pc=read(state/f'camera-clock-{s}.json')
                # Validate current epoch even while exact camera authority is between publications.
                f=buffer.frames.get(s,{})
                if f and any(q[1]['sourceEpoch']!=pc.get('sourceEpoch') for q in f.values()):buffer.invalidate(s)
                if w.get('validCameraGeometry') and w.get('frameSha256') in cache.frames:
                    m,raw,_=cache.frames[w['frameSha256']]
                    e=live_envelope(state,s,m,raw,w,authority,self.db,self.mapsha,now)
                    if e and geometry_ok(e):
                        witness=exact_packet_witness(e,pc)
                        if witness:
                            if time.monotonic()-self.last_lease.get(s,0.)>1:
                                request_native(state/'native-roi-ring',s);self.last_lease[s]=time.monotonic()
                            attached=read_native(state/'native-roi-ring',m)
                            if attached:e['nativeFrame']={'rgb':attached[0],'receipt':attached[1]}
                            buffer.offer(e,witness,mono);self.held[s]=(m,e,witness)
                # Attach the exact 2D comparator when independent existing detector has
                # finished. No frame substitution or wait on the live display.
                if s in self.held:
                    m,e,witness=self.held[s]
                    if not e.get('observed2d'):
                        p=read_pose_exact(self.db,s,m)
                        if p and p.get('registrationGeneration')==e['geometry']['registrationGeneration']:
                            e={**e,'observed2d':p};self.held[s]=(m,e,witness);buffer.offer(e,witness,mono)
                    p=observed_2d(e)
                    if p and now-e['arrivalUnix']<=1.8:self.latest2d[s]={'source':s,'observedAt':e['observedAt'],'frameSha256':e['frameSha256'],'poses':p}
                # Current independent geometry may disappear temporarily; don't display stale
                # 3D after a reported mount/lens/registration transition.
                if w.get('state') in ('moved','relocalizing','lens-transition') or (w.get('registrationSha256') and s in buffer.epochs and w['registrationSha256']!=buffer.epochs[s][3]):
                    buffer.invalidate(s);self.held.pop(s,None);self.latest2d.pop(s,None)
            except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):continue
        for s,v in list(self.latest2d.items()):
            if now-dt.datetime.fromisoformat(v['observedAt']).timestamp()>1.8:self.latest2d.pop(s)
        return list(self.latest2d.values())
    def close(self):self.db.close()
def prepare(e,basis,room):
    if len(observed_2d(e))==1 and len(crop_boxes(e))==1:
        try:return roi_rectified(e,basis,room)
        except ValueError:pass
    # Direct multi-person model, not per-camera 2D fusion. Whole calibrated view
    # remains valid when exact one-person ROI is unavailable.
    cam=e['geometry']['camera'];mc,uv,valid=rectifier(cam,basis,room)
    n=e.get('nativeFrame')
    if n is not None:rgb=n['rgb']
    else:
        im=cv2.imdecode(np.frombuffer(e['frameBytes'],np.uint8),cv2.IMREAD_COLOR)
        if im is None:raise ValueError('frame decode failed')
        rgb=cv2.cvtColor(im,cv2.COLOR_BGR2RGB)
    return {'source':e['source'],'registrationGeneration':e['geometry']['registrationGeneration'],'modelCamera':mc,'rgb':rectify(rgb,uv,valid),'knownFraction':float(valid.mean()),'crop':'full-calibrated-view'}
def infer(bundle,backend,basis,room):
    frames=bundle['frames'];items=[prepare(e,basis,room)for e in frames];key=camera_configuration_key(items,room);predict=backend([p['rgb']for p in items],[p['modelCamera']for p in items],key)
    cams={e['source']:e['geometry']['camera']for e in frames};receipts=[frame_receipt(e)for e in frames];out=[]
    for p in predict:
        score=float(p['confidence']);pts=np.asarray(p['jointsMm'],float)
        if pts.shape!=(15,3) or not np.isfinite(pts).all() or not math.isfinite(score):continue
        result=project_result(pts,cams,basis,room,receipts)
        out.append({'score':score,'passesOfficialThreshold':score>=OFFICIAL_SCORE,'sharedPose':result,'independentReprojection':{e['source']:source_comparator(result,e)for e in frames}})
    return out
def load_model(state,collector):
    import torch
    torch.set_num_threads(1);torch.set_num_interop_threads(1)
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<1800*1024**2:raise RuntimeError('GPU headroom unavailable')
    sys.path[:0]=[str(ROOT/'official/lib'),str(ROOT/'deps')]
    from core.config import config,update_config
    from models import resnet,faster_voxelpose
    for f,h in [('backbone.pth','709b82590f66aa2f806c3db433e263e8122ff44b76e82f7604f82e49ed739a75'),('panoptic.pth','13f342d9093b535337cafddbf82b2a7aa55332b53651582a4e5176c3551eaa46')]:
        if hashlib.sha256((ROOT/f).read_bytes()).hexdigest()!=h:raise RuntimeError('model digest mismatch')
    update_config(str(ROOT/'official/demo/config.yaml'));config.DEVICE='cuda:0';config.DATASET.ORI_IMAGE_SIZE=[960,512];config.DATASET.IMAGE_SIZE=[960,512]
    station=read(state/'station-room.json');pts=collector.room.points_to_mm(np.concatenate([np.asarray(x)for x in station['room']['floor']['outlines']]))
    lo,hi=pts.min(0),pts.max(0)
    if max(hi[:2]-lo[:2])>=7500:raise ValueError('room exceeds tested pretrained capture range')
    config.CAPTURE_SPEC.SPACE_CENTER=[float((lo[0]+hi[0])/2),float((lo[1]+hi[1])/2),1000.]
    assert config.CAPTURE_SPEC.MIN_SCORE==.30
    b=resnet.get(config).eval().cuda();m=faster_voxelpose.get(config).eval().cuda();b.load_state_dict(torch.load(ROOT/'backbone.pth',map_location='cuda',weights_only=True));m.load_state_dict(torch.load(ROOT/'panoptic.pth',map_location='cuda',weights_only=True))
    return FasterVoxelPoseBackend(torch,b,m,'cuda:0')
def main():
    p=argparse.ArgumentParser();p.add_argument('--seconds',type=float,default=20);p.add_argument('--stream',action='store_true');p.add_argument('--run-model',action='store_true');p.add_argument('--source',action='append');p.add_argument('--output',default=str(ROOT/'rolling-stream-latest.numeric.json'));a=p.parse_args()
    state=HOUSE/'state';sources=a.source or [s for s in source_registry(state)if (state/f'camera-clock-{s}.json').exists()]
    output=pathlib.Path(a.output).resolve()
    if output.is_relative_to(state.resolve()):raise ValueError('research shadow only; no live UI writes')
    collector=LiveCollector(state,sources);buffer=RollingCommonFrames();backend=None;last=None;counts=collections.Counter();begin=time.monotonic()
    try:
        while a.stream or time.monotonic()-begin<a.seconds:
            observed=collector.tick(buffer);b=buffer.select(time.monotonic_ns());counts['polls']+=1
            if b and b['identity']!=last:
                last=b['identity'];counts['commonBundles']+=1
                result={'kind':'common-frame-stream-shadow','physicalClockQualified':b['physicalClockQualified'],'packetSkewMs':b['skewSeconds']*1000,'commonFrameAgeMs':(time.monotonic()-b['commonNewestSeconds'])*1000,'sources':[e['source']for e in b['frames']],'nativeSourceCount':sum(bool(e.get('nativeFrame'))for e in b['frames']),'packetToDecodeMs':[w['packetToDecodeMs']for w in b['packetWitnesses']],'observed2d':observed,'productionAccepted':False,'predictions':[]}
                if a.run_model:
                    if backend is None:backend=load_model(state,collector)
                    start=time.perf_counter();pred=infer(b,backend,collector.basis,collector.room);result['predictions']=pred;result['inferenceMs']=(time.perf_counter()-start)*1000;counts['inferences']+=1;counts['acceptedModelProposals']+=sum(x['passesOfficialThreshold']for x in pred)
                tmp=output.with_suffix('.tmp');tmp.write_text(json.dumps(result,separators=(',',':')));tmp.replace(output)
                print(json.dumps({k:v for k,v in result.items()if k not in ('observed2d','predictions')}|{'proposalCount':len(result['predictions']),'acceptedModelProposals':sum(x['passesOfficialThreshold']for x in result['predictions'])}),flush=True)
            elif b is None:
                # Explicitly remove stale 3D rather than pretend a delayed prior bundle is current.
                result={'kind':'observed-2d-only','physicalClockQualified':False,'observed2d':observed,'productionAccepted':False,'predictions':[],'reason':'no fresh common timestamp bundle'}
                tmp=output.with_suffix('.tmp');tmp.write_text(json.dumps(result,separators=(',',':')));tmp.replace(output)
                counts['fallbackPolls']+=1
            time.sleep(.15)
    finally:collector.close()
    print(json.dumps({'summary':dict(counts),'sources':sources}),flush=True)
if __name__=='__main__':main()

