"""Periodic Housebot Florence proposal discovery; no raw images persisted.
One compact job at a time, every ~4.25s staggered; skip busy/voice/backpressure.
Only exact source evidence to existing single-writer world registry.
"""
from __future__ import annotations
import sys,os,datetime as dt,time,json,uuid,collections,signal
from pathlib import Path
BASE=Path(__file__).resolve().parents[3]
STAGE=BASE/'research'/'durable-inventory-stage';sys.path.insert(0,str(STAGE));sys.path.insert(0,str(BASE/'src'/'housebot'/'runtime'))
from discovery_pipeline import *
from perception_scheduler import exclusive_resource,capacity_decision
sys.path.insert(0,str(BASE/'research'/'detector-inventory-stage'))
from detector_inventory import update as update_detector
from passive_tile_lane import PassiveTileLane
from atomic_publication import write_atomic_resilient, publish_status
# Scope resilient publication to this worker; other pipeline writers unchanged.
write_atomic=write_atomic_resilient
STATUS=ROOT/'florence-discovery-status.json';PID=ROOT/'florence-discovery.pid';RECEIPT=ROOT/'inventory-enrichment-receipt.json';WORLD=ROOT/'zone-world-state.json'
VOICE=Path.home()/'AppData'/'Local'/'OrbitLocal'
INTERVAL=4.25
DETECTOR_ROOT=ROOT/'object-detections'
DEFER=ROOT/'florence-discovery-defer.json'
def read(path):
 try:return json.loads(path.read_text(encoding='utf-8-sig'))
 except (OSError,ValueError):return {}
def normalized_generation(v):
 try:return dt.datetime.fromisoformat(v.replace('Z','+00:00')).astimezone(dt.timezone.utc).isoformat()
 except Exception:return v
def voice_idle(now=None):
 t=time.time()*1000 if now is None else now
 c=read(VOICE/'housebot-conversation-status.json');m=read(VOICE/'jarvis-mic-level.json');r=read(VOICE/'jarvis-status.json')
 if not isinstance(m.get('at'),(int,float)) or not -1000<=t-m['at']<1800:return False
 if not isinstance(r.get('at'),(int,float)) or not -1000<=t-r['at']<15000 or r.get('phase')!='ready':return False
 # Conversation marker is event-driven; a prior waiting marker remains valid with
 # fresh receiver and mic evidence. No assumption from missing/stale capture.
 return c.get('active') is False and c.get('phase') in ('waiting','idle') and isinstance(c.get('at'),(int,float)) and c['at']<=t+1000
def eligible_sources(h):
 sources=h.get('sources')
 if not isinstance(sources,dict):return ()
 out=[]
 for name,q in sources.items():
  if not isinstance(q,dict) or not q.get('feedFresh') or not q.get('registrationStable'):continue
  try: age=float(q.get('feedAgeMs'));queue=float(q.get('receiverQueueAgeMs'))
  except (TypeError,ValueError):continue
  if -1000<=age<1500 and 0<=queue<500:out.append(name)
 return tuple(out)
def realtime_healthy(h):
 return bool(eligible_sources(h)) and h.get('world',{}).get('fresh') is True and h.get('audio',{}).get('fresh') is True
def world_registry():
 return read(WORLD).get('objectRegistry',{})
def prior_items(reg):
 out={}
 for q in reg.get('semanticCandidates',[]):
  if not isinstance(q,dict) or not q.get('id') or not box(q.get('bboxNormalized')):continue
  q=dict(q);latest=q.get('latestProposal');
  if isinstance(latest,dict) and box(latest.get('bboxNormalized')):q['bboxNormalized']=latest['bboxNormalized']
  q['registrationGeneration']=normalized_generation(q.get('registrationGeneration'));q.setdefault('trackId',None);q.setdefault('firstEvidenceAt',q.get('lastEvidenceAt'));q.setdefault('observedFrames',[])
  out[q['id']]=q
 return out
def pending_consumed():
 old=read(RECEIPT);reg=world_registry()
 return not old.get('scanId') or reg.get('inventoryEnrichment',{}).get('scanId')==old.get('scanId')
def select_source(last,now,round_robin,sources):
 # Fixed lane budget. Prefer overdue source; one dirty source may lead when
 # both are due. No extra model request, no queue.
 overdue=[s for s in sources if now-last.get(s,-1e9)>=3.8]
 if not overdue:return None
 if len(overdue)==1:return overdue[0]
 ages={s:now-last.get(s,-1e9) for s in overdue}
 if abs(ages[overdue[0]]-ages[overdue[1]])>=4:return max(overdue,key=lambda s:ages[s])
 dirty=[]
 for s in overdue:
  q=read(DETECTOR_ROOT/(s+'.json'));t=epoch(q.get('frameTimestamp'));tem=q.get('change') or {}
  if t is not None and time.time()-t<20 and q.get('cameraStable') and (q.get('revisitHints') or tem.get('dirty')):dirty.append(s)
 return max(dirty,key=lambda s:ages[s]) if dirty else max(overdue,key=lambda s:(ages[s],s==round_robin))
def read_detector_exact(source,attempts=8):
 # Current producer JPEG + SHA sidecar, independent of mask/VOS output.
 for _ in range(attempts):
  try:
   p=ROOT/'segmentation-input'/(source+'.json');d=read(p);raw=(ROOT/'segmentation-input'/(source+'.jpg')).read_bytes()
   t=epoch(d.get('observedAt'))
   if t is None or not -.5<=time.time()-t<=2 or hashlib.sha256(raw).hexdigest()!=d.get('sha256') or read(p)!=d:continue
   d['source']=source;d['frameSha256']=d['sha256'];d['frameVersion']=d['observedAt']+':'+d['sha256'];d['frameTimestamp']=d['observedAt']
   return d,raw,None
  except (OSError,ValueError,KeyError):pass
  time.sleep(.04)
 raise RuntimeError('no exact current detector frame')
def scene_change(source,raw,gen,previous):
 # Tiny in-memory luma grid; robust global shift removal; numeric change hint only.
 im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_REDUCED_GRAYSCALE_4)
 if im is None:return {'dirty':False,'reason':'thumbnail-unavailable'}
 x=cv2.resize(im,(80,45),interpolation=cv2.INTER_AREA).astype(np.float32)
 old=previous.get(source);previous[source]=(gen,x)
 if not old or old[0]!=gen:return {'dirty':True,'reason':'new-camera-registration'}
 delta=x-old[1];delta-=np.median(delta);mask=np.abs(delta)>18
 frac=float(mask.mean());ys,xs=np.where(mask)
 region=[int(xs.min())/80,int(ys.min())/45,(int(xs.max())+1)/80,(int(ys.max())+1)/45] if len(xs) else None
 return {'dirty':.015<=frac<=.55,'changedFraction':frac,'bboxNormalized':region,'reason':'scene-luma-change' if .015<=frac<=.55 else 'unchanged-or-global-change'}
def make_receipt(f,sg,d,prior):
 inv=Inventory({'items':prior});f['scanId']=uuid.uuid4().hex
 returned=[]
 for c in d['clusters']:
  item=inv.associate(f,sg,c)
  item['proposalEvidenceCount']=c['independentProposalViews'];item['proposalModelSha256']=d['modelSha256'];item['alternateLabels']=c['alternateLabels'];item['proposalState']='unverified-proposal' if item.get('trackId') is None else 'exact-existing-track-association'
  # Geometry is not a current object claim from a discovery-only pass.
  if item.get('trackId') is None:item['currentState']='unresolved-semantic-hypothesis'
  returned.append({k:item[k] for k in ('id','source','registrationGeneration','label','bboxNormalized','trackId','provenance','firstEvidenceAt','lastEvidenceAt','lastFrameVersion','lastFrameSha256','groundingValidated','currentState','observedFrames','proposalEvidenceCount','proposalModelSha256','alternateLabels','proposalState') if k in item})
 # Dedup exact stable candidate IDs within this output, preserve only this frame.
 items={q['id']:q for q in returned}
 meta={k:f[k] for k in ('source','frameTimestamp','frameVersion','frameSha256','registrationGeneration')}
 return {'schema':1,'scanId':f['scanId'],'completedAt':utc(),'items':items,'scanLog':{},'sources':[{**meta,'candidateCount':len(items),'groundedCount':sum(bool(x.get('groundingValidated')) for x in items.values()),'candidates':list(items.values())}],'note':'Periodic compact source-aligned discovery, proposals unresolved unless exact track evidence. No current object presence or 3D inferred.'}
def loop(max_jobs=None):
 started=utc();last={};last_frames={};last_result={};turn='living';counts=collections.Counter();due=time.monotonic();jobs=0;previous_gray={};DETECTOR_ROOT.mkdir(exist_ok=True)
 tile_last=None;lane=PassiveTileLane(ROOT/'od-tile-passive',request,encode_crop,exact_candidates,voice_idle,lambda:read(ROOT/'perception-health.json'),lambda source,gen:normalized_generation(current_reg(source))==gen)
 def report(state,reason=None):
  publish_status(STATUS,{'schema':1,'pid':os.getpid(),'startedAt':started,'updatedAt':utc(),'state':state,'reason':reason,'intervalSeconds':INTERVAL,'mode':'full-only-compact-direct-od-inventory','counts':dict(counts),'lastResult':last_result,'sourceFrameTimestamps':last_frames,'rawRetention':False,'passiveTile':tile_last,'model':'Florence-2-base-ft-MLX-4bit','peakMemoryGB':max((r.get('peakGB') or 0 for r in last_result.values()),default=0),'note':'Model proposals are not verified current object presence. Existing tracker/Molmo evidence stays separate.'},counts,sys.stderr)
 while max_jobs is None or jobs<max_jobs:
  time.sleep(max(0,due-time.monotonic()));now=time.monotonic();due=now+INTERVAL
  h=read(ROOT/'perception-health.json');ts=epoch(h.get('at'))
  reason=None
  defer=read(DEFER);expires=epoch(defer.get('expiresAt'))
  if expires is not None and time.time()<expires<=time.time()+1800:reason='authorized-heavy-benchmark-defer'
  elif ts is None or time.time()-ts>3:reason='health-stale'
  elif h.get('cpu',{}).get('utilizationPct',100)>85:reason='realtime-cpu-backpressure'
  elif not voice_idle():reason='active-or-unknown-voice'
  elif capacity_decision(h,ram_mib=1800,realtime_healthy=realtime_healthy(h))!='ready':reason='realtime-backpressure'
  elif not pending_consumed():reason='registry-pending'
  if reason:counts[reason]+=1;report('deferred',reason);continue
  source=select_source(last,now,turn,eligible_sources(h))
  if not source:counts['not-due']+=1;report('deferred','no-due-source');continue
  last[source]=now;turn='kitchen' if source=='living' else 'living'
  raw=None;detector=None
  try:
   f,raw,sg=read_detector_exact(source);f['registrationGeneration']=normalized_generation(current_reg(source))
   if not f['registrationGeneration']:counts['unregistered']+=1;report('deferred','registration-unknown');continue
   if f['frameSha256']==last_frames.get(source,{}).get('frameSha256'):counts['superseded']+=1;report('deferred','duplicate-frame');continue
   if sg is None:sg={'source':source,'frameSha256':f['frameSha256'],'registrationGeneration':f['registrationGeneration'],'instances':[]}
   else:sg['registrationGeneration']=f['registrationGeneration']
   # Recheck voice as close to admission as possible. A newly arrived active voice
   # never queues another request. Existing Mac gate rejects if heavyweight busy.
   if not voice_idle():counts['voice-race-skip']+=1;report('deferred','voice-became-active');continue
   change=scene_change(source,raw,f['registrationGeneration'],previous_gray);report('running',source);d=discover(f,raw,False)
   if d is None:counts['heavy-busy']+=1;report('deferred','heavy-gate-busy');continue
   if normalized_generation(current_reg(source))==f['registrationGeneration'] and source in eligible_sources(read(ROOT/'perception-health.json')):
    dp=DETECTOR_ROOT/(source+'.json');detector=update_detector(read(dp),f,d['clusters'],d['modelSha256'],change);write_atomic(dp,detector);counts['detectorFrames']+=1;counts['detectorBoxes']+=len(detector.get('instances',[]))
   receipt=make_receipt(f,sg,d,prior_items(world_registry()))
   write_atomic(RECEIPT,receipt)
   last_frames[source]={'frameTimestamp':f['frameTimestamp'],'frameSha256':f['frameSha256']}
   last_result[source]={'scanId':receipt['scanId'],'frameTimestamp':f['frameTimestamp'],'candidateCount':len(receipt['items']),'exactTrackCount':sum(bool(x.get('trackId')) for x in receipt['items'].values()),'excludedCount':len(d['excluded']),'elapsedSeconds':d['elapsedSeconds'],'peakGB':d['peakGB']}
   counts['published']+=1;jobs+=1;report('idle')
   # Full detection + inventory already published. Optional low cadence, existing
   # shared model gate; no queue and separate historical passive receipt.
   if detector is not None:
    try:
     z=lane.maybe_run(f,detector,raw,due,True); rr=z.get('receipt')
     if rr is not None:
      counts['passive-tile-published']+=1
      tile_last={'state':'complete','source':source,'tileId':rr['tileId'],'parentSha256':rr['frameSha256'],'registrationGeneration':rr['registrationGeneration'],'frameTimestamp':rr['frameTimestamp'],'counts':rr['counts'],'elapsedSeconds':rr['elapsedSeconds'],'workerSeconds':rr.get('workerSeconds'),'peakGB':rr.get('peakGB'),'nextFullDelaySeconds':rr.get('nextFullDelaySeconds')}
     else:
      counts['passive-tile-'+str(z.get('state'))+':'+str(z.get('reason','unspecified'))]+=1
     report('idle')
    except Exception as e:
     counts['passive-tile-error']+=1;report('idle')
  except Exception as e:counts['error']+=1;report('deferred',type(e).__name__)
  finally:raw=None
 report('complete')
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('--max-jobs',type=int);a=p.parse_args()
 if a.max_jobs is not None and not 1<=a.max_jobs<=12:raise ValueError('bounded trial')
 with exclusive_resource(ROOT/'runtime-leases'/'florence-periodic.lock') as held:
  if not held:raise SystemExit('existing process already holds discovery lease')
  PID.write_text(str(os.getpid()))
  try:loop(a.max_jobs)
  finally:
   if PID.exists() and PID.read_text().strip()==str(os.getpid()):PID.unlink()

