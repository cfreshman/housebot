"""Anonymous Bayesian-style zone support, not a calibrated count or unseen-person detector.
Consumes local numeric evidence only; correlated cameras form one observation group.
No audio localization, no repeated accumulation of the same evidence, no raw retention.
"""
import argparse,collections,datetime as dt,json,math,os,pathlib,time
UNKNOWN='unmapped-or-unknown'
MAX_AGE=15.0
def ts(v):
 try:
  if type(v) in (int,float):return float(v)
  return dt.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
 except (ValueError,TypeError,AttributeError):return None
def age(now,v):
 t=ts(v);return None if t is None else now-t
def fresh(now,v,limit):
 a=age(now,v);return a is not None and -.5<=a<=limit
def iso(now):return dt.datetime.fromtimestamp(now,dt.timezone.utc).isoformat()
def read(path):
 try:return json.loads(pathlib.Path(path).read_text(encoding='utf-8-sig'))
 except (ValueError,OSError):return {}
def odds_update(p,ratio):
 p=max(0,min(1,p));return p*ratio/max(1e-9,1-p+p*ratio)
def options(graph,source):
 zones={z['id'] for z in graph.get('zones',[]) if 'id' in z};adj={q.get('to') for q in graph.get('adjacency',[]) if q.get('from')==source}|{q.get('from') for q in graph.get('adjacency',[]) if q.get('to')==source}
 return sorted((adj&zones)-{source})+[UNKNOWN] if source in zones else sorted(zones)
def route_distribution(graph,routes,source):
 opts=options(graph,source)
 if not opts:return {UNKNOWN:1.0},0
 count=collections.Counter()
 for r in routes:
  if r.get('graphVersion')!=graph.get('version') or r.get('kind')!='coverage-region-change' or (r.get('fromZoneId') or UNKNOWN)!=source:continue
  q=r.get('toZoneId') or UNKNOWN
  if q in opts and type(r.get('observedCount')) is int and r['observedCount']>=0:count[q]+=r['observedCount']
 n=sum(count.values());return {z:(count[z]+1)/(n+len(opts)) for z in opts},n
def current_belief(world,scene,feeds,registration,audio,now=None):
 now=time.time() if now is None else now;graph=world.get('graph') or {};zones={z['id']:z for z in graph.get('zones',[]) if 'id' in z}
 world_fresh=world.get('worldEvidenceFresh') is True and fresh(now,world.get('asOf'),2)
 reg_fresh=fresh(now,registration.get('updatedAt'),2);reg=registration.get('sources',{}) if reg_fresh else {}
 source_health={}
 for n,m in feeds.items():
  c=reg.get(n,{})
  source_health[n]={'fresh':fresh(now,m.get('observedAt'),2.5),'registered':c.get('validForWorldGeometry') is True,'ageMs':round(max(0,age(now,m.get('observedAt')))*1000,1) if age(now,m.get('observedAt')) is not None else None,'detections':m.get('detections') if type(m.get('detections')) is int else None}
 audio_items=[{'category':x.get('category'),'label':x.get('label'),'ageMs':round(max(0,age(now,x.get('lastEvidenceAt')))*1000,1),'peakScore':x.get('peakScore')} for x in audio.get('active',[]) if fresh(now,x.get('lastEvidenceAt'),2) and x.get('category') in ('footsteps','door')]
 audio_fresh=fresh(now,audio.get('observedAt'),2)
 footsteps=audio_fresh and any(x['category']=='footsteps' and type(x.get('peakScore')) in (int,float) and x['peakScore']>=.7 for x in audio_items)
 people=world.get('people') or [];observed=[p for p in people if world_fresh and p.get('isCurrentlyObserved') is True and fresh(now,p.get('lastConfirmedAt'),1.0)]
 positive=collections.Counter(p.get('currentZoneId') for p in observed if p.get('currentZoneId') in zones)
 packets=[]
 # Track IDs may fragment or be correlated, so max support rather than multiplying/adding across track hypotheses.
 # Use latest observation per zone only; a current unrelated track cannot prove nobody else exists.
 seen_anchors={}
 if world_fresh:
  for p in people:
   t=age(now,p.get('lastConfirmedAt'))
   if t is None or not -.5<=t<=MAX_AGE or p.get('isCurrentlyObserved') is True:continue
   z=p.get('lastKnownZoneId')
   if z not in zones or p.get('lastKnownGraphVersion')!=graph.get('version'):continue
   if z not in seen_anchors or t<seen_anchors[z][0]:seen_anchors[z]=(max(0,t),p)
 for z,(t,p) in seen_anchors.items():
  if positive[z]:continue
  # Explicit time constant, not learned from occupancy ground truth.
  survival=.96*math.exp(-t/6.0);audio_applied=False;method='route-conditioned survival';support={};n=0
  if p.get('state')=='last_exit_into_unobserved_zone':
   support={UNKNOWN:survival};method='observed exit; no named destination'
  else:
   b=p.get('localizationBelief') or {};conditional=b.get('zoneMassConditionalOnMappedReachableFloor') or []
   if b.get('state')=='predicted' and fresh(now,b.get('observedAt'),1.2) and conditional:
    e=b.get('existenceScore');survival=min(survival,max(0,min(1,e))) if type(e) in (int,float) else survival
    # Prior geometry and camera detections from same upstream tracker; never add them as independent evidence.
    support={x['zoneId']:survival*max(0,min(1,float(x['mass']))) for x in conditional if x.get('zoneId') in zones and type(x.get('mass')) in (int,float)}
    method='upstream conditional motion prior; no independent negative update'
   else:
    dist,n=route_distribution(graph,world.get('routes') or [],z)
    leave=1-math.exp(-t/4.0);support={x:survival*leave*w for x,w in dist.items()};support[z]=survival*(1-leave)+support.get(z,0)
    # Unlocalized audio changes only survival, never the destination weights or observed state.
    if footsteps and not observed and t<=4:
     new=odds_update(survival,1.25);support={x:v*new/max(survival,1e-9) for x,v in support.items()};survival=new;audio_applied=True
   # One soft negative packet per zone; not multiplied by correlated cameras or temporal frames.
  for dest,v in list(support.items()):
   if dest in zones and method=='route-conditioned survival':
    sources=zones[dest].get('cameraCandidates',[])
    statuses=[source_health.get(s,{}) for s in sources]
    if statuses and all(q.get('fresh') and q.get('registered') and q.get('detections')==0 for q in statuses):
     support[dest]=odds_update(v,.8)
  packets.append({'anchorZoneId':z,'ageMs':round(t*1000,1),'method':method,'routeObservations':n,'audioApplied':audio_applied,'support':support})
 out=[]
 for z,zone in zones.items():
  contributing=[(p['support'].get(z,0),p) for p in packets];best=max(contributing,key=lambda q:q[0],default=(None,None))
  observed_here=positive[z]
  statuses=[source_health.get(s,{}) for s in zone.get('cameraCandidates',[])]
  if observed_here:
   prob=1.0;state='observed_occupied';evidenceAge=min(max(0,age(now,p.get('lastConfirmedAt')))*1000 for p in observed if p.get('currentZoneId')==z);sources=['current confirmed anonymous camera track (single fused evidence packet)']
  elif not world_fresh or not best[1] or best[0]<=0:
   prob=None;state='unknown';evidenceAge=None;sources=[]
  else:
   prob=round(best[0],4);state='modeled_presence' if prob>=.5 else 'uncertain_not_currently_observed';evidenceAge=best[1]['ageMs'];sources=[best[1]['method']]
   if best[1]['audioApplied']:sources.append('weak unlocalized footstep activity hint; no zone attribution')
   if statuses and all(q.get('fresh') and q.get('registered') and q.get('detections')==0 for q in statuses) and best[1]['method']=='route-conditioned survival':sources.append('single weak current no-pose packet; possible occlusion')
  route_prior,route_n=route_distribution(graph,world.get('routes') or [],z)
  out.append({'routePrior':{'observedTransitions':route_n,'conditionalOnDeparture':[{'zoneId':k,'probability':round(v,4)} for k,v in sorted(route_prior.items(),key=lambda x:-x[1])]},'zoneId':z,'label':zone.get('label'),'modeledOccupancySupport':prob,'state':state,'observedTrackCount':observed_here,'evidenceAgeMs':round(evidenceAge,1) if evidenceAge is not None else None,'evidence':sources,'observedRouteSamples':best[1]['routeObservations'] if best[1] else 0,'cameraCoverageHypothesis':zone.get('coverageHypothesis'),'cameraCandidates':zone.get('cameraCandidates',[])})
 return {'schema':1,'asOf':iso(now),'sourceAsOf':world.get('asOf'),'worldEvidenceFresh':world_fresh,'graphVersion':graph.get('version'),'zones':out,'observedTrackCount':len(observed),'observedOutsideMappedCount':sum(p.get('currentZoneId') not in zones for p in observed),'unmappedOrUnknownSupport':round(max((p['support'].get(UNKNOWN,0) for p in packets),default=0),4) if any(UNKNOWN in p['support'] for p in packets) else None,'audio':{'fresh':audio_fresh,'unlocalizedActivityHints':audio_items if audio_fresh else [],'note':'Single microphone, possible playback or guests; cannot localize a zone or establish presence.'},'sourceHealth':source_health,'note':'Conditional modeled support for recent observed anonymous track hypotheses, not calibrated probability of all occupants. Overlapping camera detections are already fused; max over correlated or fragmented tracks. Unknown never means empty; no inference about unseen occupants. Rates and likelihood ratios are explicit conservative assumptions; route distribution is empirical.'}
def write(path,value):
 t=path.with_name(path.name+'.'+str(os.getpid())+'.tmp')
 try:
  t.write_text(json.dumps(value,separators=(',',':')),encoding='utf8')
  for _ in range(5):
   try:os.replace(t,path);return
   except PermissionError:time.sleep(.012)
 except OSError:pass
 finally:
  try:t.unlink(missing_ok=True)
  except OSError:pass
def snapshot(root):
 return current_belief(read(root/'zone-world-state.json'),read(root/'station-room.json'),{s:read(root/'feeds'/f'{s}.json') for s in ('kitchen','living')},read(root/'camera-registration-validity.json'),read(root/'audio-events.json'))
def main():
 p=argparse.ArgumentParser();p.add_argument('--state',type=pathlib.Path,required=True);p.add_argument('--output',type=pathlib.Path);p.add_argument('--watch',type=float,default=0);a=p.parse_args()
 while True:
  v=snapshot(a.state)
  if a.output:write(a.output,v)
  if not a.watch:print(json.dumps(v));return
  time.sleep(max(.5,a.watch))
if __name__=='__main__':main()

