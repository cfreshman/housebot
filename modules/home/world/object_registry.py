"""Object-centric evidence registry inspired by ConceptGraphs (ICRA 2024).
No new 3D geometry without depth/multiview support. No raw images or cross-camera identity by label.
"""
from __future__ import annotations
import collections,datetime as dt,hashlib,json,math,re,statistics,time
from pathlib import Path
try:
    from .camera_lens import alternate,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv
except ImportError:
    from camera_lens import alternate,ray_one,pixel_one,pixel_to_tangent,camera_points_to_uv

from functools import lru_cache

@lru_cache(maxsize=16384)
def _utc_stamp(value):
    # Only explicit UTC strings are independent of host time-zone changes.
    # An evicted value is parsed again. No observation is discarded.
    return dt.datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()

def stamp(x):
    try:
        if x is None:return None
        if type(x)is str and x.endswith(('Z','+00:00')):return _utc_stamp(x)
        return dt.datetime.fromisoformat(x.replace('Z','+00:00')).timestamp()
    except (TypeError,ValueError,AttributeError):return None
def public_track(q,now):
    # Age is a projection of the retained observation timestamp, not evidence.
    r={k:v for k,v in q.items() if k not in ('_recentInventoryFrames','lastModelAgeSeconds')}
    first,last=stamp(q.get('firstModelObservedAt')),stamp(q.get('lastModelObservedAt'))
    if first is not None and last is not None:r['lastModelAgeSeconds']=round(max(0,now-last),3)
    return r
def finite3(v):return isinstance(v,(list,tuple)) and len(v)==3 and all(isinstance(t,(int,float)) and math.isfinite(t) for t in v)
def verified_surface_anchor(o,geometry):
    # Carry the existing validated surface anchor; this is not an outline
    # centroid, a current detection, or a new fitted object position.
    if o.get('status')!='verified-surface-candidate' or not o.get('id') or (o.get('coordinateFrame') or geometry.get('coordinateFrame'))!='station-display' or not finite3(o.get('anchor')):return None
    evidence=o.get('identityEvidence') or {};fit=evidence.get('fitViews') or [];held=evidence.get('heldoutViews') or []
    sha=lambda v:isinstance(v,str) and re.fullmatch(r'[0-9a-fA-F]{64}',v) is not None
    if not fit or not held or not sha(o.get('sourceCheckpointSha256')) or not isinstance(o.get('visiblePointCount'),int) or o['visiblePointCount']<=0:return None
    if any(not isinstance(v,dict) or not isinstance(v.get('name'),str) or not sha(v.get('frameSha256')) or not sha(v.get('maskSha256')) for v in fit+held):return None
    reproj=o.get('reprojection') or []
    fitted={v['name'] for v in fit};tested={v['name'] for v in held}
    proven_fit={v.get('name') for v in reproj if isinstance(v,dict) and v.get('holdout') is False}
    proven_test={v.get('name') for v in reproj if isinstance(v,dict) and v.get('holdout') is True}
    if not fitted.issubset(proven_fit) or not tested.issubset(proven_test) or fitted&tested:return None
    return {'position':list(o['anchor']),'coordinateFrame':'station-display','method':'existing verified measured-surface anchor; not an outline centroid','sourceObjectId':o['id'],'sourceCheckpointSha256':o['sourceCheckpointSha256'],'visiblePointCount':o['visiblePointCount'],'identityEvidence':{'fitViews':fit,'heldoutViews':held,'source':evidence.get('source')},'reprojection':reproj,'currentlyObserved':False}

def objkey(o):
    if o.get('id'):return str(o['id'])
    evidence={'label':o.get('label'),'coordinateFrame':o.get('coordinateFrame'),'method':o.get('method'),'views':[r.get('name') for r in o.get('reprojection',[]) if isinstance(r,dict)]}
    return 'map:'+hashlib.sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest()[:20]
def project_point(p,c):
    # Exactly the current calibrated approximate SuperView inverse side-warp.
    v=[p[i]-c['position'][i] for i in range(3)]
    x,y,z=(sum(v[i]*c['matrix'][i][j] for i in range(3)) for j in range(3))
    if z<=0:return None
    if alternate(c):
        q=pixel_one((x,y,z),c);return tuple(q) if q is not None else None
    r=math.hypot(x,y);theta=math.atan2(r,z)
    if theta>=1.52:return None
    rad=theta+c['k']*theta**3;fx=rad*x/max(r,1e-9);fy=rad*y/max(r,1e-9)
    target=abs(fx)*c['f']/c['cx'];s=c['stretch']
    hi=min(1.,math.sqrt(1/(3*s))) if s>1/3 else 1.
    maximum=hi*(1-s*hi*hi)
    if target>maximum+1e-8:return None
    # Non-monotone edge region is ambiguous; abstain rather than choose a fake match.
    if s>1/3 and target>1-s+1e-8:return None
    lo=0.
    for _ in range(28):
        mid=(lo+hi)/2
        if mid*(1-s*mid*mid)<target:lo=mid
        else:hi=mid
    u=(lo+hi)/2*(1 if fx>=0 else -1)
    px=(u*c['cx']+c['cx'])/(2*c['cx']);py=(fy*c['f']+c['cy'])/(2*c['cy'])
    if not (0<=px<=1 and 0<=py<=1):return None
    return (px,py)
def raster(polygons,w=160,h=90):
    """Scanline raster union for actual normalized outlines; approximation explicitly bounded by grid."""
    pixels=set()
    for p in polygons:
        if len(p)<3:continue
        lo=max(0,int(min(y for _,y in p)*h));hi=min(h-1,int(max(y for _,y in p)*h))
        for j in range(lo,hi+1):
            yc=(j+.5)/h;cross=[]
            for a,b in zip(p,p[1:]+p[:1]):
                if (a[1]>yc)!=(b[1]>yc):cross.append(a[0]+(yc-a[1])*(b[0]-a[0])/(b[1]-a[1]))
            cross.sort()
            for a,b in zip(cross[::2],cross[1::2]):
                i0=max(0,math.ceil(a*w-.5));i1=min(w-1,math.floor(b*w-.5))
                pixels.update(j*w+i for i in range(i0,i1+1))
    return pixels
def iou(a,b):return len(a&b)/len(a|b) if a and b else 0.
def compatible(a,b):return bool(set(re.findall(r'[a-z0-9]+',str(a).lower()))&set(re.findall(r'[a-z0-9]+',str(b).lower())))
def existence_fields(q,e,now):
    # Producer counts/intervals are actual model observations, not repeated snapshots or propagated masks.
    if not isinstance(e,dict):return
    for k in ('firstModelObservedAt','lastModelObservedAt','confirmedAt','lastVisibleEvidenceAt','existenceUntil'):
        if stamp(e.get(k)) is not None:q[k]=e[k]
    for k in ('confirmationStatus','existenceState','visualState','visualReason','knownStatic','ttlSeconds','consistentModelObservedSeconds','confirmedDurationSeconds'):
        if k in e:q[k]=e[k]
    if isinstance(e.get('modelObservationIntervals'),list):q['modelObservationIntervals']=[x for x in e['modelObservationIntervals'][-32:] if stamp(x.get('firstModelObservedAt')) is not None and stamp(x.get('lastModelObservedAt')) is not None]
    if isinstance(e.get('modelObservations'),int):q['modelObservations']=max(q.get('modelObservations',0),e['modelObservations'])
    first,last=stamp(q.get('firstModelObservedAt')),stamp(q.get('lastModelObservedAt'))
    if first is not None and last is not None:q['modelEvidenceSpanSeconds']=round(max(0,last-first),3)
    q['intervalNote']='Intervals record actual distinct model-observation timestamps and counts, not continuous visibility or presence.'

def structural_label(label):
    words=re.findall(r'[a-z]+',str(label).lower())
    return bool(words and words[-1] in ('wall','walls','floor','floors','ceiling','ceilings','roof','roofs'))
def normalized_box(b):
    return isinstance(b,list) and len(b)==4 and all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and 0<=v<=1 for v in b) and b[0]<b[2] and b[1]<b[3]
def box_iou(a,b):
    if not normalized_box(a) or not normalized_box(b):return 0.
    area=lambda p:(p[2]-p[0])*(p[3]-p[1]);inter=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
    return inter/max(1e-12,area(a)+area(b)-inter)
def numeric_grounding(data):
    if not isinstance(data,dict):return None
    out={};points=data.get('nativePointNormalized');masks=data.get('nativeMaskBounds');region=data.get('cropRegion');sha=data.get('cropSha256');age=data.get('resultAgeMs')
    def point(p):return isinstance(p,list) and len(p)==2 and all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and 0<=v<=1 for v in p)
    if isinstance(points,list):out['nativePointNormalized']=[p for p in points[:32] if point(p)]
    if isinstance(masks,list):out['nativeMaskBounds']=[b for b in masks[:32] if normalized_box(b)]
    if normalized_box(region):out['cropRegion']=region
    if isinstance(sha,str) and re.fullmatch(r'[0-9a-fA-F]{64}',sha):out['cropSha256']=sha
    if isinstance(age,(int,float)) and not isinstance(age,bool) and math.isfinite(age) and age>=0:out['resultAgeMs']=age
    for key,limit in (('semanticName',120),('semanticModel',160)):
        value=data.get(key)
        if isinstance(value,str) and 0<len(value)<=limit and all(c.isprintable() for c in value):out[key]=value
    return out or None

def candidate_evidence(v):
    keys=('label','source','registrationGeneration','lastEvidenceAt','lastFrameVersion','lastFrameSha256','groundingValidated','provenance','bboxNormalized','groundingEvidence')
    return {k:v[k] for k in keys if k in v}|{'state':'historical-semantic-evidence','currentlyObserved':False,'mapped3D':False}
def grounded(v):return v.get('groundingValidated') is True and v.get('provenance')=='native-grounded-region-hypothesis'
def evidence_time(v):return stamp((v or {}).get('lastEvidenceAt')) or -1

def supplement_same_ground(old,new):
    # Exact grounded frame/timestamp/shape may gain independently verified missing metadata.
    # Never replace existing native geometry, identity or prior proof with a same-frame conflict.
    if not (old and new and grounded(old) and grounded(new) and old.get('lastFrameVersion')==new.get('lastFrameVersion') and evidence_time(old)==evidence_time(new) and old.get('bboxNormalized')==new.get('bboxNormalized')):return old
    before=old.get('groundingEvidence') or {};extra=new.get('groundingEvidence') or {}
    if before.get('cropSha256') and extra.get('cropSha256') and before['cropSha256']!=extra['cropSha256']:return old
    if not extra:return old
    merged=before|{k:v for k,v in extra.items() if k not in before}
    return old|{'groundingEvidence':merged}

def merge_candidate(old,evidence,id,structural=False):
    old=old or {};prior=candidate_evidence(old) if old else None;latest=old.get('latestProposal') or prior;last=old.get('lastGroundedEvidence') or (prior if prior and grounded(prior) else None)
    if old:
        anchor=latest or prior
        # Stable proposal IDs belong to one camera registration + named region, not physical objects.
        if anchor.get('source')!=evidence.get('source') or (stamp(anchor.get('registrationGeneration')) if anchor.get('registrationGeneration') else None)!=(stamp(evidence.get('registrationGeneration')) if evidence.get('registrationGeneration') else None) or ' '.join(re.findall(r'[a-z0-9]+',str(anchor.get('label')).lower()))!=' '.join(re.findall(r'[a-z0-9]+',str(evidence.get('label')).lower())) or max(box_iou(anchor.get('bboxNormalized'),evidence.get('bboxNormalized')),box_iou((last or {}).get('bboxNormalized'),evidence.get('bboxNormalized')))<.40:
            return None
    if latest is None or evidence_time(evidence)>evidence_time(latest) or (evidence_time(evidence)==evidence_time(latest) and grounded(evidence) and not grounded(latest)):latest=evidence
    elif evidence_time(evidence)==evidence_time(latest):latest=supplement_same_ground(latest,evidence)
    if grounded(evidence) and (last is None or evidence_time(evidence)>evidence_time(last)):last=evidence
    elif grounded(evidence) and evidence_time(evidence)==evidence_time(last):last=supplement_same_ground(last,evidence)
    history=list(old.get('evidenceHistory') or ([prior] if prior else []));key=lambda v:(v.get('lastFrameVersion'),bool(grounded(v)))
    if not any(key(x)==key(evidence) for x in history):history.append(evidence)
    else:history=[supplement_same_ground(x,evidence) if key(x)==key(evidence) else x for x in history]
    history=sorted(history,key=evidence_time)[-12:]
    main=last or latest
    return main|{'id':id,'state':('grounded-region-hypothesis-last-known' if last else 'unresolved-semantic-hypothesis-last-known'),'entityKind':'structural-region' if structural else 'discrete-region-hypothesis','lastGroundedEvidence':last,'latestProposal':latest,'evidenceHistory':history,'note':'No persistent object identity, current presence, or mapped 3D location inferred.'}

class ObjectRegistry:
    def __init__(self,previous=None):
        previous=previous or {};self.tracks=dict(previous.get('tracks') or {});self.nodes=dict(previous.get('nodes') or {});self.links=dict(previous.get('links') or {});self.semanticCandidates=dict(previous.get('semanticCandidates') or {});self.structuralCandidates=dict(previous.get('structuralCandidates') or {});self.inventoryStatus=dict(previous.get('inventoryStatus') or {});self.inventoryRetention=dict(previous.get('inventoryRetention') or {});self.last_frame={}
        self.projection_cache={}
        # Migrate older region receipts, preserving original historical evidence.
        for id,q in list(self.semanticCandidates.items()):
            structure=structural_label(q.get('label'));target=self.structuralCandidates if structure else self.semanticCandidates
            if structure:self.semanticCandidates.pop(id,None)
            if not q.get('latestProposal'):q=merge_candidate(None,candidate_evidence(q),id,structure)
            target[id]=q
        # State after process restart is last-known until new authentic observation.
        for q in self.tracks.values():q.pop('lastModelAgeSeconds',None);q['state']='not-currently-observed';q['currentBboxNormalized']=None
    def checkpoint(self):return {'tracks':self.tracks,'nodes':self.nodes,'links':self.links,'semanticCandidates':self.semanticCandidates,'structuralCandidates':self.structuralCandidates,'inventoryStatus':self.inventoryStatus,'inventoryRetention':self.inventoryRetention}

    def prune_unverified_inventory(self,now,ttl=600,limit=128):
        """Bound only unsupported discrete region proposals, never grounded/structural or observed tracks."""
        expired=0;overflow=0;groups=collections.defaultdict(list)
        for id,q in list(self.semanticCandidates.items()):
            if q.get('lastGroundedEvidence') or grounded(q):continue
            at=evidence_time(q.get('latestProposal') or q)
            if at<0 or now-at>ttl:
                self.semanticCandidates.pop(id,None);expired+=1;continue
            groups[q.get('source','unknown')].append((at,id))
        for source,items in groups.items():
            items.sort(reverse=True)
            for _,id in items[limit:]:self.semanticCandidates.pop(id,None);overflow+=1
        prior=self.inventoryRetention
        self.inventoryRetention={'unverifiedTtlSeconds':ttl,'unverifiedLimitPerSource':limit,'expiredUnverifiedTotal':int(prior.get('expiredUnverifiedTotal',0))+expired,'overflowUnverifiedTotal':int(prior.get('overflowUnverifiedTotal',0))+overflow,'remainingUnverifiedBySource':{k:min(limit,len(v)) for k,v in groups.items()},'groundedRetained':sum(bool(q.get('lastGroundedEvidence') or grounded(q)) for q in self.semanticCandidates.values()),'structuralRetained':len(self.structuralCandidates),'lastPrunedAt':dt.datetime.fromtimestamp(now,dt.timezone.utc).isoformat() if expired or overflow else prior.get('lastPrunedAt'),'note':'Only unsupported discrete region proposals are age/cap limited; grounded history, structural regions and observed tracks are never pruned here.'}
        return self.inventoryRetention

    def enrich_inventory(self,receipt):
        """An exact local receipt adds historical semantics, never visibility, presence, identity merge or new geometry."""
        if not isinstance(receipt,dict) or receipt.get('schema')!=1 or not isinstance(receipt.get('items'),dict):raise ValueError('inventory schema')
        stats={'accepted':0,'associatedTracks':0,'regionCandidates':0,'unresolvedCandidates':0,'structuralCandidates':0,'stableIdConflicts':0,'rejected':0}
        for item in receipt['items'].values():
            if not isinstance(item,dict):stats['rejected']+=1;continue
            id=item.get('id');label=item.get('label');source=item.get('source');reg=item.get('registrationGeneration');version=item.get('lastFrameVersion');sha=item.get('lastFrameSha256');at=item.get('lastEvidenceAt');b=item.get('bboxNormalized');identity=item.get('trackId');provenance=item.get('provenance')
            prefix,sep,suffix=version.rpartition(':') if isinstance(version,str) else ('','','')
            valid_box=isinstance(b,list) and len(b)==4 and all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and 0<=v<=1 for v in b) and b[0]<b[2] and b[1]<b[3]
            if not (isinstance(id,str) and 0<len(id)<=256 and isinstance(label,str) and 0<len(label)<=120 and source in ('living','kitchen') and isinstance(sha,str) and re.fullmatch(r'[0-9a-fA-F]{64}',sha) and sep and suffix.lower()==sha.lower() and stamp(prefix) is not None and stamp(at) is not None and abs(stamp(prefix)-stamp(at))<1e-4 and valid_box and (reg is None or stamp(reg) is not None)):
                stats['rejected']+=1;continue
            evidence={k:item.get(k) for k in ('label','source','registrationGeneration','lastEvidenceAt','lastFrameVersion','lastFrameSha256','groundingValidated','provenance','bboxNormalized')}
            evidence['state']='historical-semantic-evidence';evidence['currentlyObserved']=False;evidence['mapped3D']=False
            native=numeric_grounding(item.get('groundingEvidence'))
            if native:evidence['groundingEvidence']=native
            key=str(identity)+'@'+str(reg) if isinstance(identity,str) and identity.startswith(source+':') and reg is not None else None
            q=self.tracks.get(key) if key else None
            recent=q.get('_recentInventoryFrames',[]) if q else []
            exact=bool(q and q.get('source')==source and q.get('registrationGeneration')==reg and compatible(q.get('label'),label) and (version in recent or version==q.get('frameVersion') or version==q.get('lastModelFrameVersion')))
            if exact and provenance=='existing-track-semantic-association':
                old=q.get('semanticEvidence') or {}
                if (stamp(old.get('lastEvidenceAt')) or -1)<=stamp(at):q['semanticEvidence']=evidence|{'association':'exact-source-track-frame','note':'Historical semantics associated to exact source-local track evidence; current observation remains independent.'}
                self.semanticCandidates.pop(id,None);self.structuralCandidates.pop(id,None);stats['associatedTracks']+=1
            else:
                structure=structural_label(label);target=self.structuralCandidates if structure else self.semanticCandidates;other=self.semanticCandidates if structure else self.structuralCandidates
                merged=None if id in other else merge_candidate(target.get(id),evidence,id,structure)
                if merged is None:stats['stableIdConflicts']+=1;stats['rejected']+=1;continue
                target[id]=merged
                stats['structuralCandidates' if structure else 'regionCandidates' if grounded(evidence) else 'unresolvedCandidates']+=1
            stats['accepted']+=1
        self.inventoryStatus={'scanId':receipt.get('scanId'),'completedAt':receipt.get('completedAt'),**stats,'note':'Inventory evidence is historical. Current object geometry/presence is provided only by the perception tracker.'}
        return self.inventoryStatus

    def public_tracks(self,now=None):
        now=time.time() if now is None else now
        return [public_track(q,now) for q in self.tracks.values()]

    def update(self,geometry,graph,camera_frames,now,*,publish_tracks=True):
        active_nodes=set()
        for i,o in enumerate(geometry.get('objects') or []):
            if not isinstance(o,dict):continue
            outline=[v for v in o.get('outline',[]) if finite3(v)]
            key=objkey(o)
            if key in active_nodes:key=key+':'+hashlib.sha256(json.dumps(outline).encode()).hexdigest()[:10]
            active_nodes.add(key);self.nodes[key]={'id':key,'label':o.get('label'),'geometryStatus':o.get('status'),'state':'mapped-candidate',
              'coordinateFrame':o.get('coordinateFrame') or geometry.get('coordinateFrame'),'outline':outline,
              'center':[sum(p[j] for p in outline)/len(outline) for j in range(3)] if outline else None,
              'method':o.get('method'),'planeEvidence':o.get('planeEvidence'),'reprojection':o.get('reprojection')}
            surface=verified_surface_anchor(o,geometry)
            if surface:self.nodes[key].update(surfaceAnchor=surface['position'],surfaceAnchorEvidence=surface)
        for key,node in self.nodes.items():
            if key not in active_nodes:node['state']='previous-map-candidate';node['note']='Not currently published by geometry source; not evidence of object removal.'
        cmap={c['id']:c for c in graph.cameras}
        for source,d in camera_frames.items():
            seen=set();proposals=[];frame=d.get('frameVersion');ts=stamp(d.get('frameTimestamp'))
            current=ts is not None and -.5<=now-ts<=2.
            lifetime_records={str(e.get('instanceTrackId')):e for e in (d.get('trackEvidence') or []) if isinstance(e,dict) and e.get('instanceTrackId')} if current else {}
            reg=d.get('registrationGeneration');session=d.get('trackingSession')
            stable=d.get('cameraStable') is True and source in cmap and stamp(reg) is not None and abs((stamp(cmap[source].get('registrationGeneration')) or -1)-stamp(reg))<1e-5
            if current:
                for o in d.get('instances') or []:
                    if not isinstance(o,dict) or not o.get('label'):continue
                    temporal=o.get('instanceTrackId') if session else None
                    oid=(str(temporal)+'@'+str(reg)) if temporal else f"{source}:frame:{frame}:{o.get('id')}"
                    seen.add(oid);q=self.tracks.setdefault(oid,{'id':oid,'source':source,'trackingSession':session,'instanceTrackId':temporal,'firstModelObservedAt':None,'modelObservations':0})
                    provenance=o.get('provenance','model-observed' if not temporal else 'unknown')
                    observed=provenance=='model-observed'
                    last_detect=o.get('observedDetectionAt') or (d.get('frameTimestamp') if observed else None)
                    if observed and q.get('lastModelFrameVersion')!=frame:
                        q['modelObservations']+=1;q['lastModelFrameVersion']=frame;q['lastModelObservedAt']=last_detect
                        if not q.get('firstModelObservedAt'):q['firstModelObservedAt']=last_detect
                        q['lastObservedBboxNormalized']=o.get('bboxNormalized')
                    elif last_detect and not q.get('lastModelObservedAt'):q['lastModelObservedAt']=last_detect
                    q.update({'state':'observed-2d' if observed else 'propagated-2d' if provenance=='video-propagated' else 'unverified-2d','label':o.get('label'),'confidence':o.get('confidence'),
                              'frameTimestamp':d.get('frameTimestamp'),'frameVersion':frame,'registrationGeneration':reg,'cameraStable':stable,
                              'currentBboxNormalized':o.get('bboxNormalized'),'maskPixels':o.get('maskPixels'),'provenance':provenance,'propagation':o.get('propagation'),
                              'identityScope':'source-local-temporal-track' if temporal else 'single-frame-only','lastSeenAt':d.get('frameTimestamp')})
                    existence_fields(q,lifetime_records.get(str(temporal)),now)
                    if temporal and stable and frame and (observed or provenance=='video-propagated'):
                        recent=q.setdefault('_recentInventoryFrames',[])
                        if not recent or recent[-1]!=frame:q['_recentInventoryFrames']=(recent+[frame])[-128:]
                    if not observed or not temporal or not stable or q.get('lastAssociationFrameVersion')==frame:continue
                    q['lastAssociationFrameVersion']=frame
                    contour=o.get('contoursNormalized') or [];det=raster(contour)
                    candidates=[]
                    for mid in active_nodes:
                        node=self.nodes[mid]
                        if not compatible(q['label'],node['label']) or not str(node['geometryStatus']).startswith('verified') or len(node['outline'])<3:continue
                        cachekey=(mid,source,str(reg),hashlib.sha256(json.dumps(node['outline']).encode()).hexdigest()[:12])
                        if cachekey not in self.projection_cache:
                            polygon=[project_point(p,cmap[source]) for p in node['outline']]
                            self.projection_cache[cachekey]=raster([polygon]) if all(p is not None for p in polygon) else set()
                        overlap=iou(det,self.projection_cache[cachekey])
                        if overlap>=.50:candidates.append((overlap,mid))
                    candidates.sort(reverse=True)
                    if candidates and (len(candidates)==1 or candidates[0][0]-candidates[1][0]>=.10):
                        score,mid=candidates[0];proposals.append((score,mid,oid))
            # Confirmed but currently occluded/missing objects retain identity evidence only.
            for temporal,e in lifetime_records.items():
                oid=temporal+'@'+str(reg);q=self.tracks.setdefault(oid,{'id':oid,'source':source,'trackingSession':session,'instanceTrackId':temporal,'firstModelObservedAt':None,'modelObservations':0,'identityScope':'source-local-temporal-track'})
                existence_fields(q,e,now);q['label']=e.get('label',q.get('label'));q['registrationGeneration']=reg;q['cameraStable']=stable
                if oid not in seen:q['state']='not-currently-observed';q['currentBboxNormalized']=None
            # Same source/frame cannot independently assign two masks to one mapped object.
            assigned=set()
            for score,mid,oid in sorted(proposals,reverse=True):
                if mid in assigned:continue
                assigned.add(mid);key=oid+'->'+mid
                link=self.links.setdefault(key,{'sourceObjectId':oid,'mapObjectId':mid,'kind':'map-reprojection-association','modelObservedFrames':0,'iouHistory':[],'frameEvidence':[]})
                link['modelObservedFrames']+=1;link['iouHistory']=(link['iouHistory']+[round(score,4)])[-20:]
                link['frameEvidence']=(link['frameEvidence']+[{'frameVersion':frame,'frameTimestamp':d.get('frameTimestamp'),'registrationGeneration':reg,'iou':round(score,4),'grid':'160x90 normalized masks'}])[-8:]
                link['lastObservedAt']=d.get('frameTimestamp');link['medianIoU']=statistics.median(link['iouHistory'])
                link['state']='reprojection-supported' if link['modelObservedFrames']>=3 and link['medianIoU']>=.50 else 'candidate'
            for oid,q in self.tracks.items():
                if q.get('source')==source and oid not in seen:
                    q['state']='not-currently-observed';q['currentBboxNormalized']=None
            self.last_frame[source]=frame
        # Older source tracks are retained for permanence, but frame-local IDs are not persistent entities.
        for oid,q in list(self.tracks.items()):
            last=stamp(q.get('lastSeenAt'))
            if q.get('source') not in camera_frames or last is None or now-last>2:
                q['state']='not-currently-observed';q['currentBboxNormalized']=None
            first_model,last_model=stamp(q.get('firstModelObservedAt')),stamp(q.get('lastModelObservedAt'));until=stamp(q.get('existenceUntil'));confirmed=stamp(q.get('confirmedAt'))
            if first_model is not None and last_model is not None:q['modelEvidenceSpanSeconds']=round(max(0,last_model-first_model),3)
            if confirmed is not None:q['confirmedDurationSeconds']=round(max(0,min(now,until if until is not None else now)-confirmed),3)
            if until is not None and now>until:q['existenceState']='expired-last-known';q['visualState']='not-currently-observed'
            elif q.get('state')=='not-currently-observed' and q.get('confirmationStatus')=='established' and q.get('existenceState') not in ('expired-last-known','last-known-may-be-occluded'):q['existenceState']='last-known-may-be-occluded';q['visualState']='not-currently-observed'
            if last is not None and now-last>120:q.pop('_recentInventoryFrames',None)
            if q.get('identityScope')=='single-frame-only' and q['state']=='not-currently-observed':del self.tracks[oid]
        edges=[]
        for q in self.tracks.values():
            if q['state'] in ('observed-2d','propagated-2d'):
                edges.append({'kind':'seen-in-camera','from':q['id'],'to':q['source'],'state':q['state'],'frameVersion':q['frameVersion']})
        for link in self.links.values():
            q=self.tracks.get(link['sourceObjectId']) or {};node=self.nodes.get(link['mapObjectId']) or {}
            edges.append({**link,'currentlyObserved':q.get('state')=='observed-2d','mapCurrentlyPublished':node.get('state')=='mapped-candidate',
                          'note':'Projection-based association of existing measured map object; not new 3D fusion or evidence of unseen present position.'})
        for mid in active_nodes:
            node=self.nodes[mid];c=node.get('center')
            if finite3(c):
                zone=graph.zone_at((c[0],c[2]))
                if zone:edges.append({'kind':'mapped-centroid-in-coverage-zone','from':mid,'to':zone,'state':'geometry-derived'})
            elif finite3(node.get('surfaceAnchor')):
                a=node['surfaceAnchor'];zone=graph.zone_at((a[0],a[2]))
                if zone:edges.append({'kind':'mapped-surface-anchor-in-coverage-zone','from':mid,'to':zone,'state':'geometry-derived','note':'Existing measured surface anchor, not current visibility.'})
        return {'schema':1,'method':'ConceptGraphs-inspired object-centric evidence registry (2D projection association until actual depth-supported fusion)','source':'https://arxiv.org/abs/2309.16650','tracks':self.public_tracks(now) if publish_tracks else None,'semanticCandidates':list(self.semanticCandidates.values()),'structuralCandidates':list(self.structuralCandidates.values()),'inventoryEnrichment':self.inventoryStatus,'inventoryRetention':self.inventoryRetention,'mapNodes':list(self.nodes.values()),'relations':edges,
                'note':'Object absence from a frame is unknown/not observed, not removal. Model-observed and video-propagated differ. Map candidates retained with provenance; no fresh 3D claims from 2D labels.'}