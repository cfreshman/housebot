"""Independent continuous common-frame direct multi-view inference lane.
Consumes existing live sampled snapshots + exact calibration + packet-PTS witnesses.
Never opens a camera, drives a display, or treats receipt time as optical exposure.
"""
import threading,argparse,collections,contextlib,datetime as dt,hashlib,json,math,pathlib,sqlite3,sys,time
from fractions import Fraction
ROOT=pathlib.Path(__file__).resolve().parent;HOUSE=ROOT.parent.parent
sys.path[:0]=[str(HOUSE/'src'),str(HOUSE/'src/housebot/perception'),str(ROOT/'actual-pair')]
from housebot.runtime.observation import video_observation
import platform,winreg
import numpy as np,cv2
from frame_witness_cache import FrameWitnessCache
from shadow_evidence_native_candidate import common_room,source_registry,read,live_envelope,read_pose_exact
from shadow_pose_native_candidate import exact_frame,geometry_ok,observed_2d,crop_boxes,roi_rectified,source_comparator,frame_receipt,OFFICIAL_SCORE
from joint_pose_geometry import camera_configuration_key,rectifier,rectify,project_result
from native_roi_ring import read_native,request_native
from joint_pose_pipeline import FasterVoxelPoseBackend
cv2.setNumThreads(1)
# Real same-receiver monotonic clock identity, stable across source processes
# within the same Windows boot. No conversion to capture/exposure time.
with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\PrefetchParameters") as _k:
    _boot=winreg.QueryValueEx(_k,"BootId")[0]
ARRIVAL_DOMAIN=f"{platform.node().lower()}:qpc:boot:{_boot}"
def observation_envelope(e,w):
    c=e['captureClock'];g=e['geometry'];s=e['source']
    result=video_observation(s,f"{s}:model-free-source-pts-2hz",e['frameSha256'],c,source_domain_id=f"{s}:native-pts:{c['transportEpoch']}",arrival_domain_id=ARRIVAL_DOMAIN,geometry={'frameId':'room-display','mapVersion':g['mapTransformSha256'],'calibrationId':g['registrationSha256'],'units':'display'},capture_time=None)
    source=e.get('sourceObservation')
    if source and source['observationId']!=result['observationId']:raise ValueError('producer observation identity mismatch')
    return result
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
class LatestCommonJoin:
    """Exactly one newest frame per primary; exactly one replaceable pending tuple.
    No accumulated frame history or FIFO. Take advances a monotone watermark."""
    def __init__(self,primary,skew_s=.150,age_s=2.5):
        self.primary=tuple(primary);self.latest={};self.epochs={};self.pending=None;self.last_emitted=-1;self.skew_ns=int(skew_s*1e9);self.age_ns=int(age_s*1e9);self.lock=threading.Lock();self.replaced=0;self.out_of_order=0;self.emitted=0
    def invalidate(self,source):
        with self.lock:
            self.latest.pop(source,None);self.epochs.pop(source,None)
            if self.pending and any(x['source']==source for x in self.pending['frames']):self.pending=None
    def offer(self,e,w,now_ns):
        if not(w and geometry_ok(e) and exact_frame(e)):return False
        s=e['source'];k=epoch(e);t=w['packetMonoNs']
        with self.lock:
            # An epoch transition invalidates pending tuples referencing this source.
            if k!=self.epochs.get(s):
                self.latest.pop(s,None);self.epochs[s]=k
                if self.pending and any(x['source']==s for x in self.pending['frames']):self.pending=None
            if now_ns-t>self.age_ns or t<=self.last_emitted:self.out_of_order+=1;return False
            old=self.latest.get(s)
            if old and t<old[1]['packetMonoNs']:self.out_of_order+=1;return False
            if old and t==old[1]['packetMonoNs']:
                if e['frameSha256']!=old[0]['frameSha256']:self.out_of_order+=1;return False
                e={**e,'observed2d':e.get('observed2d') or old[0].get('observed2d')}
                if e.get('nativeFrame') is None and old[0].get('nativeFrame') is not None:e['nativeFrame']=old[0]['nativeFrame']
            self.latest[s]=(e,w)
            for source,z in list(self.latest.items()):
                if now_ns-z[1]['packetMonoNs']>self.age_ns:self.latest.pop(source)
            if not all(x in self.latest for x in self.primary):return True
            chosen=[self.latest[x]for x in self.primary];t0=min(x[1]['packetMonoNs']for x in chosen);t1=max(x[1]['packetMonoNs']for x in chosen);group=chosen[0][0]['geometry']['mapTransformSha256']
            if t1-t0>self.skew_ns or t0<=self.last_emitted or any(q[0]['geometry']['mapTransformSha256']!=group for q in chosen):return True
            # Extra sources are opportunistic only; never hold back the primary pair.
            for source,q in self.latest.items():
                u=q[1]['packetMonoNs']
                if source not in self.primary and q[0]['geometry']['mapTransformSha256']==group and max(t1,u)-min(t0,u)<=self.skew_ns:chosen.append(q);t0=min(t0,u);t1=max(t1,u)
            if self.pending is not None:
                if t0<=self.pending['commonMonoNs']:return True
                self.replaced+=1
            chosen.sort(key=lambda x:x[0]['source'])
            self.pending={'frames':[x[0]for x in chosen],'packetWitnesses':[x[1]for x in chosen],'physicalClockQualified':False,'commonMonoNs':t0,'commonNewestSeconds':t0/1e9,'skewSeconds':(t1-t0)/1e9,'uncertaintySeconds':None,'identity':tuple((x[0]['source'],x[0]['frameSha256'])for x in chosen)}
            return True
    def take(self,now_ns):
        with self.lock:
            q=self.pending
            if q is None:return None
            self.pending=None
            if q['commonMonoNs']<=self.last_emitted or now_ns-q['commonMonoNs']>self.age_ns:
                self.out_of_order+=1;return None
            self.last_emitted=q['commonMonoNs'];self.emitted+=1
            # No reuse or retention of already emitted source frames.
            for s,z in list(self.latest.items()):
                if z[1]['packetMonoNs']<=next((w['packetMonoNs'] for e,w in zip(q['frames'],q['packetWitnesses']) if e['source']==s),self.last_emitted):self.latest.pop(s,None)
            return q
class LiveCollector:
    """Read only the newest exact witness-qualified snapshot per source.
    No video history, FIFO, additional capture, or delay to align live streams."""
    def __init__(self,state,sources):
        from shadow_evidence_native_candidate import native_sample,qualified_sample
        self.native_sample=native_sample;self.qualified_sample=qualified_sample;self.state=state;self.sources=sources;self.db=sqlite3.connect((state/'observations.sqlite').as_uri()+'?mode=ro',uri=True,timeout=.2,check_same_thread=False);self.db.execute('PRAGMA query_only=ON')
        self.basis,self.room,self.mapsha=common_room(state);self.last_lease={};self.latest2d={}
    def tick(self,buffer):
        state=self.state;now=time.time();mono=time.monotonic_ns()
        authority=read(state/'camera-calibration-status.json')
        basis,room,mapsha=common_room(state)
        if mapsha!=self.mapsha:
            for source in self.sources:buffer.invalidate(source)
            self.basis=basis;self.room=room;self.mapsha=mapsha
        for s in self.sources:
            w=authority.get('sources',{}).get(s,{})
            try:
                pc=read(state/f'camera-clock-{s}.json')
                if s in buffer.epochs and buffer.epochs[s][0]!=pc.get('sourceEpoch'):buffer.invalidate(s)
                if w.get('state') in ('moved','relocalizing','lens-transition') or (w.get('registrationSha256') and s in buffer.epochs and w['registrationSha256']!=buffer.epochs[s][3]):
                    buffer.invalidate(s);self.latest2d.pop(s,None)
                # Monocular observation remains truthful even without world registration.
                recent=self.db.execute("SELECT observed_at,payload FROM observations WHERE source=? AND kind='pose' AND observed_at>=? ORDER BY observed_at DESC LIMIT 1",(s,dt.datetime.fromtimestamp(now-1.8,dt.timezone.utc).isoformat())).fetchone()
                if recent:
                    q=json.loads(recent[1]);qposes=q.get('poses')or[];qsha=q.get('brokerFrameSha256')
                    if qposes and qsha:self.latest2d[s]={'source':s,'observedAt':recent[0],'frameSha256':qsha,'poses':qposes}
                if not w.get('validCameraGeometry'):continue
                # Prefer the registrar's single latest witnessed frame. During
                # upgrade or slot unavailability, retain exact-current fallback.
                sample=self.qualified_sample(state,s,w)
                if sample is None:sample=self.native_sample(state,s)
                if sample is None:continue
                m,raw=sample;e=live_envelope(state,s,m,raw,w,authority,self.db,self.mapsha,now)
                if not e:continue
                e['sourceObservation']=m.get('observation')
                # Existing compatible detector may return rejected proposals too;
                # exactly one accepted person supports one calibrated ROI.
                qrow=self.db.execute("SELECT payload FROM observations WHERE source=? AND observed_at=? AND kind='pose' LIMIT 5",(s,e['observedAt'])).fetchall()
                for (payload,) in qrow:
                    q=json.loads(payload)
                    if q.get('brokerFrameSha256')==e['frameSha256'] and e.get('observed2d'):
                        e['observed2d']['candidateBoxes']=[x['box']for x in q.get('candidates',[])if x.get('accepted') is True and x.get('box') is not None]
                        break
                p=observed_2d(e)
                if p:self.latest2d[s]={'source':s,'observedAt':e['observedAt'],'frameSha256':e['frameSha256'],'poses':p}
                if not geometry_ok(e):continue
                witness=exact_packet_witness(e,pc)
                if not witness:continue
                if time.monotonic()-self.last_lease.get(s,0.)>1:
                    request_native(state/'native-roi-ring',s);self.last_lease[s]=time.monotonic()
                attached=read_native(state/'native-roi-ring',m)
                if attached:e['nativeFrame']={'rgb':attached[0],'receipt':attached[1]}
                buffer.offer(e,witness,mono)
            except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):continue
        for s,v in list(self.latest2d.items()):
            if now-dt.datetime.fromisoformat(v['observedAt']).timestamp()>1.8:self.latest2d.pop(s)
        return list(self.latest2d.values())
    def close(self):self.db.close()

_STATIC_CALIBRATED_MAPS={}
def prepare(e,basis,room):
    # Direct multi-person model, not per-camera 2D fusion. Whole calibrated view
    # remains valid when exact one-person ROI is unavailable.
    cam=e['geometry']['camera'];g=e['geometry'];key=(g['registrationSha256'],g['mapTransformSha256'],g['lensEpoch'],room.display_units_per_metre,tuple(room.display_to_model.ravel()),tuple(room.origin_display))
    prior=_STATIC_CALIBRATED_MAPS.get(e['source'])
    if prior is None or prior[0]!=key:
        mc,uv,valid=rectifier(cam,basis,room);_STATIC_CALIBRATED_MAPS[e['source']]=(key,mc,uv,valid)
    else:_,mc,uv,valid=prior
    if len(observed_2d(e))==1 and len(crop_boxes(e))==1:
        try:return roi_rectified(e,basis,room,base=(mc,uv,valid))
        except ValueError:pass
    n=e.get('nativeFrame')
    if n is not None:rgb=n['rgb']
    else:
        im=cv2.imdecode(np.frombuffer(e['frameBytes'],np.uint8),cv2.IMREAD_COLOR)
        if im is None:raise ValueError('frame decode failed')
        rgb=cv2.cvtColor(im,cv2.COLOR_BGR2RGB)
    return {'source':e['source'],'registrationGeneration':e['geometry']['registrationGeneration'],'modelCamera':mc,'rgb':rectify(rgb,uv,valid),'knownFraction':float(valid.mean()),'crop':'full-calibrated-view'}
def infer(bundle,backend,basis,room):
    frames=bundle['frames'];t=time.perf_counter();items=[prepare(e,basis,room)for e in frames];rect_ms=(time.perf_counter()-t)*1000;key=camera_configuration_key(items,room);t=time.perf_counter();predict=backend([p['rgb']for p in items],[p['modelCamera']for p in items],key);model_ms=(time.perf_counter()-t)*1000
    cams={e['source']:e['geometry']['camera']for e in frames};receipts=[frame_receipt(e)for e in frames];out=[]
    for p in predict:
        score=float(p['confidence']);pts=np.asarray(p['jointsMm'],float)
        if pts.shape!=(15,3) or not np.isfinite(pts).all() or not math.isfinite(score):continue
        result=project_result(pts,cams,basis,room,receipts)
        out.append({'score':score,'officialLocalizedWorldHypothesis':True,'passesOfficialThreshold':score>=OFFICIAL_SCORE,'officialImageOverlayEligible':score>=OFFICIAL_SCORE,'geometryStatus':'provisional; no physical clock or independent held-out view','sharedPose':result,'independentReprojection':{e['source']:source_comparator(result,e)for e in frames}})
    return out,{'rectificationMs':rect_ms,'neuralModelMs':model_ms,'roiSources':[e['source'] for e,x in zip(frames,items) if x.get('crop')!='full-calibrated-view'],'independentlyObservedPersonCounts':[len(observed_2d(e)) for e in frames],'modelQuality':getattr(backend,'latest_quality',None)}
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

def attach_exact_validation(result,probes,db):
    """Only latest numeric hypothesis receipt, no video history retained.
    Enrich when legacy independent exact-frame observation later completes."""
    checks={}
    for q in probes:
        p=read_pose_exact(db,q['source'],{'observedAt':q['observedAt'],'sha256':q['frameSha256']})
        if p:
            pp={**q,'observed2d':p};poses=observed_2d(pp);status='observed-person' if poses else 'observed-empty'
            checks[q['source']]={'status':status,'personCount':len(poses),'observationId':p.get('observationId')}
            for x in result['predictions']:x['independentReprojection'][q['source']]=source_comparator(x['sharedPose'],pp)
        else:checks[q['source']]={'status':'not-yet-available','personCount':None,'observationId':None}
    if checks==result.get('exactIndependentValidation'):return False
    result['exactIndependentValidation']=checks
    rankable=[(i,x)for i,x in enumerate(result['predictions'])if all(m.get('comparableJoints',0)>=3 and m.get('normalizedMedianBodyDiagonal')is not None for m in x['independentReprojection'].values())]
    result['rankedProvisionalWorldCandidateIndex']=min(rankable,key=lambda v:max(m['normalizedMedianBodyDiagonal']for m in v[1]['independentReprojection'].values()))[0]if rankable else None
    return True

def publication_result(result,now_ns,max_age_ns,observed):
    # The existing join age applies to finished output too, not only dequeue.
    # Never re-label an obsolete hypothesis with a fresh publication timestamp.
    if result.get('kind')=='common-frame-stream-shadow':
        age_ns=now_ns-result['commonPacketMonoNs'];result['commonFrameAgeMs']=age_ns/1e6
        if age_ns>max_age_ns:
            return {'kind':'observed-2d-only','physicalClockQualified':False,'observed2d':observed,'productionAccepted':False,'predictions':[],'reason':'common timestamp tuple expired before publication','discardedCommonFrameAgeMs':age_ns/1e6}
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--seconds',type=float,default=20);p.add_argument('--stream',action='store_true');p.add_argument('--run-model',action='store_true');p.add_argument('--station-provisional',action='store_true');p.add_argument('--source',action='append');p.add_argument('--output',default=str(ROOT/'latest-common-stream.numeric.json'));a=p.parse_args()
    state=HOUSE/'state';sources=a.source or ['living','kitchen'];output=pathlib.Path(a.output).resolve()
    if output.is_relative_to(state.resolve()) and not (a.station_provisional and a.run_model and output==(state/'direct-joint-pose-latest.json').resolve()):raise ValueError('only exact owner Station provisional receipt path allowed')
    collector=LiveCollector(state,sources);buffer=LatestCommonJoin(sources[:2]);backend=None;counts=collections.Counter();begin=time.monotonic();stop=threading.Event();shared={'observed':[],'error':None}
    def feed():
        while not stop.is_set():
            try:shared['observed']=collector.tick(buffer);counts['polls']+=1
            except Exception as exc:shared['error']=type(exc).__name__;print('collector',type(exc).__name__,flush=True)
            stop.wait(.10)
    th=threading.Thread(target=feed,daemon=True);th.start();last_output=0.;last_kind=None;last_result=None;last_probes=[];vdb=sqlite3.connect((state/'observations.sqlite').as_uri()+'?mode=ro',uri=True,timeout=.2);vdb.execute('PRAGMA query_only=ON')
    def publish(result):
        result=publication_result(result,time.monotonic_ns(),buffer.age_ns,shared['observed'])
        if result.get('reason')=='common timestamp tuple expired before publication':counts['expiredBeforePublication']+=1
        result.setdefault('resultProducedAt',dt.datetime.now(dt.timezone.utc).isoformat())
        result['scope']='owner-local-station-provisional' if a.station_provisional else 'research-shadow'
        tmp=output.with_suffix('.tmp');tmp.write_text(json.dumps(result,separators=(',',':')))
        try:tmp.replace(output)
        except PermissionError:counts['metadataReplaceMisses']+=1
        return result
    try:
        while a.stream or time.monotonic()-begin<a.seconds:
            b=buffer.take(time.monotonic_ns());observed=shared['observed']
            if b:
                counts['commonBundles']+=1
                result={'kind':'common-frame-stream-shadow','physicalClockQualified':False,'packetSkewMs':b['skewSeconds']*1000,'commonPacketMonoNs':b['commonMonoNs'],'sourcePts90k':[w['sourcePts90k']for w in b['packetWitnesses']],'inferenceStartAgeMs':(time.monotonic()-b['commonNewestSeconds'])*1000,'sources':[e['source']for e in b['frames']],'nativeSourceCount':sum(bool(e.get('nativeFrame'))for e in b['frames']),'packetToDecodeMs':[w['packetToDecodeMs']for w in b['packetWitnesses']],'observed2d':observed,'productionAccepted':False,'predictions':[],'sourceFrameReceipts':[frame_receipt(e)for e in b['frames']],'observations':[observation_envelope(e,w)for e,w in zip(b['frames'],b['packetWitnesses'])],'packetWitnesses':b['packetWitnesses']}
                if a.run_model:
                    if backend is None:backend=load_model(state,collector)
                    start=time.perf_counter();pred,timing=infer(b,backend,collector.basis,collector.room);result['predictions']=pred;result.update(timing);rankable=[(i,x) for i,x in enumerate(pred) if all(m.get('comparableJoints',0)>=3 and m.get('normalizedMedianBodyDiagonal') is not None for m in x['independentReprojection'].values())];result['rankedProvisionalWorldCandidateIndex']=min(rankable,key=lambda v:max(m['normalizedMedianBodyDiagonal']for m in v[1]['independentReprojection'].values()))[0] if rankable else None;result['inferenceMs']=(time.perf_counter()-start)*1000;counts['inferences']+=1;counts['acceptedModelProposals']+=sum(x['passesOfficialThreshold']for x in pred)
                last_probes=[{k:e[k] for k in ('source','frameSha256','observedAt','width','height','geometry')}|({'nativeFrame':{'receipt':e['nativeFrame']['receipt']}}if e.get('nativeFrame')else {})for e in b['frames']]
                attach_exact_validation(result,last_probes,vdb);published=publish(result);last_result=result if published is result else None
                last_output=time.monotonic();last_kind=published['kind']
                print(json.dumps({k:v for k,v in result.items()if k not in ('observed2d','predictions','sourceFrameReceipts','observations','packetWitnesses')}|{'proposalCount':len(result['predictions']),'acceptedModelProposals':sum(x['passesOfficialThreshold']for x in result['predictions']),'publishedKind':last_kind}),flush=True)
            elif last_kind is None or (last_kind!='observed-2d-only' and (time.monotonic()-last_output>1.5 or (last_result is not None and time.monotonic_ns()-last_result['commonPacketMonoNs']>buffer.age_ns))):
                result={'kind':'observed-2d-only','physicalClockQualified':False,'observed2d':observed,'productionAccepted':False,'predictions':[],'reason':'no fresh common timestamp tuple'}
                publish(result);last_kind=result['kind'];last_result=None;last_probes=[];counts['fallbackEvents']+=1
            elif last_result is not None and time.monotonic()-last_output<=1.5 and attach_exact_validation(last_result,last_probes,vdb):
                published=publish(last_result);last_kind=published['kind'];last_result=last_result if published is last_result else None;counts['lateExactValidation']+=1
            time.sleep(.05)
    finally:stop.set();th.join(timeout=2);collector.close();vdb.close()
    print(json.dumps({'summary':dict(counts),'sources':sources,'pendingReplacements':buffer.replaced,'outOfOrderDropped':buffer.out_of_order,'emitted':buffer.emitted,'latestPerSource':{s:1 for s in buffer.latest},'pendingPairCount':int(buffer.pending is not None)}),flush=True)
if __name__=='__main__':main()






