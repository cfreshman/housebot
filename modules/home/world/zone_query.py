"""Compact typed queries; no raw imagery and no current-location claim from stale evidence."""
import argparse,datetime as dt,json,time
from pathlib import Path
try:
    from . import object_epoch
except ImportError:
    import object_epoch
try:
    from .object_appearance import matching_profiles,load_appearance
except ImportError:
    from object_appearance import matching_profiles,load_appearance
def stamp(v):
    try:return dt.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
    except (ValueError,TypeError,AttributeError):return None
def detector_inventory(root,now,limit,source=None,track_id=None,boundary=None):
    """Separate detector-only evidence, never a mask-derived map association."""
    try:g=json.loads((root/'camera-registration-validity.json').read_text(encoding='utf-8-sig'))
    except (OSError,ValueError,TypeError):g={}
    gt=stamp(g.get('updatedAt'));guard_fresh=gt is not None and -.5<=now-gt<=2
    all_tracks=[];sources={}
    for src in ('living','kitchen'):
        if source and source!=src:continue
        try:d=json.loads((root/'object-detections'/f'{src}.json').read_text(encoding='utf-8-sig'))
        except (OSError,ValueError,TypeError):
            sources[src]={'available':False};continue
        if not isinstance(d,dict) or d.get('source')!=src or d.get('schema')!=1 or d.get('maskRequired') is not False or not isinstance(d.get('tracks'),dict) or not isinstance(d.get('instances'),list):
            sources[src]={'available':False};continue
        if not object_epoch.since(boundary,d.get('frameTimestamp')):
            sources[src]={'available':False,'reason':'no detector frame in this learning period'}
            continue
        at=stamp(d.get('frameTimestamp'));gen=stamp(d.get('registrationGeneration'));guard=g.get('sources',{}).get(src,{})
        fresh=guard_fresh and guard.get('validForWorldGeometry') is True and gen is not None and gen==stamp(guard.get('registrationGeneration')) and at is not None and -.5<=now-at<=2
        active={q.get('instanceTrackId') for q in d.get('instances',[]) if isinstance(q,dict) and q.get('detectorProvenance')=='native-od-model-observed'}
        rows=[]
        for k,t in (d.get('tracks') or {}).items():
            if track_id and track_id!=k or not isinstance(t,dict):continue
            if not object_epoch.since(boundary,t.get('firstObservedAt')) or not object_epoch.since(boundary,t.get('lastObservedAt')):continue
            last=stamp(t.get('lastObservedAt'))
            current=fresh and k in active and last==at and stamp(t.get('registrationGeneration'))==gen
            q={f:t.get(f) for f in ('id','source','label','registrationGeneration','firstObservedAt','lastObservedAt','lastBboxNormalized','modelObservations','confirmationStatus','physicalIdentityVerified','mapped3D','model')}
            q.update({'currentlyObserved':bool(current),'currentBboxNormalized':q['lastBboxNormalized'] if current else None,'lastObservationAgeSeconds':round(max(0,now-last),2) if last is not None else None,'evidenceState':'model-observed-2d' if current else 'last-known-not-currently-observed','latestDetectorReceipt':(t.get('observations') or [None])[-1]})
            rows.append(q)
        sources[src]={'available':True,'lastDetectorAt':d.get('frameTimestamp'),'detectorFrameFresh':bool(fresh),'registrationCurrent':bool(guard_fresh and guard.get('validForWorldGeometry') is True and gen==stamp(guard.get('registrationGeneration'))),'knownRegionTracks':len(rows),'repeatedRegionTracks':sum(q.get('confirmationStatus')=='repeated-detector-evidence' for q in rows),'latestFrameBoxCount':len(active),'currentModelObservedBoxCount':sum(q['currentlyObserved'] for q in rows),'revisitHints':(d.get('revisitHints') or [])[:limit] if guard_fresh and guard.get('validForWorldGeometry') is True and gen==stamp(guard.get('registrationGeneration')) else []}
        all_tracks.extend(rows)
    all_tracks.sort(key=lambda q:(not q['currentlyObserved'],q.get('confirmationStatus')!='repeated-detector-evidence',-(stamp(q.get('lastObservedAt')) or 0)))
    return {'available':any(q.get('available') for q in sources.values()),'sources':sources,'tracks':all_tracks[:limit],'totalRegionTrackCount':len(all_tracks),'repeatedRegionTrackCount':sum(q.get('confirmationStatus')=='repeated-detector-evidence' for q in all_tracks),'method':'native Florence OD box observations (no segmentation)', 'note':'Repeated model class/location evidence is not verified physical identity. Last-known source image locations stay historical; no unseen presence or mapped3D; none means not observed, not absent.'}
def query(state,kind='summary',now=None,limit=12,source=None,track_id=None,since=None,appearance=None):
    now=time.time() if now is None else now;limit=max(1,min(int(limit),100));a=stamp(state.get('asOf'))
    fresh=state.get('worldEvidenceFresh') is True and a is not None and -.5<=now-a<=2
    g=state.get('graph') or {};people=[]
    for p in state.get('people') or []:
        if track_id and track_id not in (p.get('id'),p.get('upstreamTrackId')):continue
        current=fresh and p.get('isCurrentlyObserved') is True
        b=p.get('localizationBelief') if fresh else None
        pred=not current and isinstance(b,dict) and b.get('state')=='predicted'
        q={k:p.get(k) for k in ('id','trackerRunId','upstreamTrackId','lastKnownPosition','lastKnownZoneId','lastKnownGraphVersion','lastConfirmedAt','lastEvidence','lastPortalCrossing','lastExitIntoUnobservedZone')}
        q.update({'isCurrentlyObserved':current,'localizationState':'observed' if current else 'predicted' if pred else 'unknown','state':p.get('state') if fresh else 'unknown','currentPosition':p.get('currentPosition') if current else None,'currentZoneId':p.get('currentZoneId') if current else None})
        if isinstance(b,dict):q['localizationBelief']={k:v for k,v in b.items() if k!='cellMassConditionalOnMappedReachableFloor'}
        people.append(q)
    active=[p for p in people if p['localizationState']!='unknown'];unknown=sorted((p for p in people if p['localizationState']=='unknown'),key=lambda p:p.get('lastConfirmedAt') or '',reverse=True)
    counts={'observedCount':sum(p['isCurrentlyObserved'] for p in active),'predictedTrackCount':sum(p['localizationState']=='predicted' for p in active),'historicalUnknownTrackCount':len(unknown)}
    zones=[{k:v for k,v in z.items() if k!='cellRuns'} for z in g.get('zones') or []]
    portals=[{k:v for k,v in p.items() if k not in ('corners','floorSegmentXZ','evidence')}|{'evidence':{k:v for k,v in (p.get('evidence') or {}).items() if k in ('source','fitImages','heldoutImages','maxHeldoutMedianPx','wallMatch')} if isinstance(p.get('evidence'),dict) else p.get('evidence')} for p in g.get('portals') or []]
    objects=state.get('objects') or {};mapped=[{k:v for k,v in p.items() if k!='outline'} for p in objects.get('mappedCandidates') or []];camera=[]
    for q in objects.get('cameraObservations') or []:
        if source and q.get('source')!=source:continue
        f=stamp(q.get('frameTimestamp'));cur=fresh and f is not None and -.5<=now-f<=2
        camera.append({k:v for k,v in q.items() if k!='objects'}|{'fresh':cur,'objects':[{**o,'state':o.get('state') if cur else 'stale-2d'} for o in q.get('objects') or []]})
    registry=state.get('objectRegistry') or {};tracks=[]
    for o in registry.get('tracks') or []:
        if source and source!=o.get('source'):continue
        t=stamp(o.get('lastSeenAt'));current=fresh and t is not None and -.5<=now-t<=2 and o.get('state') in ('observed-2d','propagated-2d')
        tracks.append({k:v for k,v in o.items() if k not in ('lastAssociationFrameVersion','lastModelAgeSeconds','_recentInventoryFrames')}|{'state':o.get('state') if current else 'not-currently-observed','currentBboxNormalized':o.get('currentBboxNormalized') if current else None})
    # Compute age only for returned rows, from their retained source times.
    # Older checkpoint ages are never trusted as current read evidence.
    selected_tracks=sorted(tracks,key=lambda o:(o.get('state')=='not-currently-observed',-(stamp(o.get('lastSeenAt')) or 0)))[:limit]
    for row in selected_tracks:
        first,last=stamp(row.get('firstModelObservedAt')),stamp(row.get('lastModelObservedAt'))
        if first is not None and last is not None:row['lastModelAgeSeconds']=round(max(0,now-last),3)
    profiles=matching_profiles(registry.get('mapNodes') or [],appearance)
    objectRegistry={'method':registry.get('method'),'note':registry.get('note'),'tracks':selected_tracks,
      'knownTrackCount':registry.get('knownTrackCountBySource',{}).get(source,len(tracks)) if source else registry.get('knownTrackCount',len(tracks)),'mappedNodes':[{k:v for k,v in n.items() if k!='outline'}|({'appearanceEvidence':profiles[n['id']]} if n.get('id') in profiles else {}) for n in registry.get('mapNodes') or []],
      'relations':[{k:v for k,v in e.items() if k not in ('iouHistory','frameEvidence')}|{'currentlyObserved':bool(fresh and e.get('currentlyObserved'))} for e in registry.get('relations') or [] if e.get('kind')!='seen-in-camera']}
    # Region hypotheses are distinct from current independently tracked objects.
    # Prefer verified geometry history over recent ambiguous discovery proposals.
    grounded=[];unresolved=[]
    def receipt(e):
        if not isinstance(e,dict):return None
        return {k:e.get(k) for k in ('label','source','registrationGeneration','lastEvidenceAt','lastFrameVersion','lastFrameSha256','groundingValidated','provenance','bboxNormalized','semanticValidated','semanticName','groundingEvidence') if k in e}
    for c in registry.get('semanticCandidates') or []:
        if not isinstance(c,dict) or source and source!=c.get('source'):continue
        if track_id and track_id!=c.get('id'):continue
        last=c.get('lastGroundedEvidence') or (c if c.get('groundingValidated') else None)
        proposal=c.get('latestProposal') or (c if not c.get('groundingValidated') else None)
        q={'id':c.get('id'),'source':c.get('source'),'label':c.get('label'),'currentlyObserved':False,'mapped3D':False,
           'lastGroundedEvidence':receipt(last),'latestProposal':receipt(proposal),'note':'Image-region historical evidence, not verified current presence or 3D identity.'}
        if last:grounded.append(q)
        else:unresolved.append(q)
    grounded.sort(key=lambda c:stamp((c.get('lastGroundedEvidence') or {}).get('lastEvidenceAt')) or 0,reverse=True)
    unresolved.sort(key=lambda c:stamp((c.get('latestProposal') or {}).get('lastEvidenceAt')) or 0,reverse=True)
    objectRegistry['inventory']={'groundedLastKnown':grounded[:limit],'unresolvedProposals':unresolved[:min(limit,12)],
      'groundedRegionCount':len(grounded),'unresolvedProposalCount':len(unresolved),'lastScan':registry.get('inventoryEnrichment'),
      'note':'Grounded image regions are last-known evidence only. Unresolved proposals are not confirmed objects; current presence requires independent tracked camera observations.'}
    routes=sorted(state.get('routes') or [],key=lambda r:(r.get('observedCount') or 0,r.get('lastObservedAt') or ''),reverse=True)
    dwell=[{k:v for k,v in h.items() if k!='cells'}|{'topObservedCells':sorted(h.get('cells') or [],key=lambda q:q.get('observedPersonSeconds') or 0,reverse=True)[:limit],'observedCellCount':len(h.get('cells') or [])} for h in state.get('heatmaps') or []]
    events=list(state.get('recentEvents') or []);start=stamp(since) if since else None
    if track_id:events=[e for e in events if e.get('trackId')==track_id or any(p.get('id')==e.get('trackId') for p in people)]
    if start is not None:events=[e for e in events if (stamp(e.get('observedAt')) or 0)>=start]
    if source:events=[e for e in events if source in ((e.get('evidence') or {}).get('sources') or [])]
    base={'asOf':state.get('asOf'),'sourceObservedAt':state.get('sourceObservedAt'),'worldEvidenceFresh':fresh,'graphVersion':g.get('version'),'coordinateFrame':g.get('coordinateFrame'),'geometryStatus':g.get('geometryStatus'),'note':'Observed current positions are actual; prediction conditional and bounded; otherwise location unknown. No inferred identity.'}
    if kind=='people':base.update(counts|{'people':active+unknown[:limit]})
    elif kind=='zones':base.update({'zones':zones,'adjacency':g.get('adjacency') or [],'coverageLimit':g.get('coverageLimit'),'method':g.get('partitionMethod')})
    elif kind=='portals':base.update({'portals':portals,'portalNote':g.get('portalNote')})
    elif kind=='dwell':base.update({'heatmaps':dwell,'heatmapNote':state.get('heatmapNote')})
    elif kind=='routes':base.update({'routes':routes[:limit],'routeNote':state.get('routeNote')})
    elif kind=='objects':base.update({'cameraObservations':camera,'mappedCandidates':mapped,'objectRegistry':objectRegistry})
    elif kind=='events':base.update({'events':events[-limit:]})
    elif kind=='summary':base.update(counts|{'currentAndRecentPeople':active+unknown[:3],'zones':zones,'portals':portals,'observedPersonSeconds':sum(x.get('observedPersonSeconds',0) for x in dwell),'observedRoutes':routes[:4],'objects':{'mappedCandidates':mapped,'sourceSummary':[{'source':q['source'],'fresh':q['fresh'],'objects':[(o.get('label'),o.get('confidence')) for o in q['objects']]} for q in camera],'registryTrackCount':objectRegistry['knownTrackCount'],'inventoryGroundedRegionCount':len(grounded),'inventoryUnresolvedProposalCount':len(unresolved),'registryRelations':objectRegistry['relations'][:4],'mappedAppearanceProfiles':list(profiles.values())},'coverageLimit':g.get('coverageLimit')})
    else:raise ValueError('unknown world query')
    return base
def main():
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--kind',choices=['summary','people','zones','portals','dwell','routes','objects','events'],default='summary');p.add_argument('--limit',type=int,default=12);p.add_argument('--source');p.add_argument('--track-id');p.add_argument('--since');a=p.parse_args()
    boundary=object_epoch.load(Path(a.state).parent) if a.kind in ('summary','objects') else None
    try:
        state=json.loads(Path(a.state).read_text(encoding='utf-8-sig'))
        reg=state.get('objectRegistry') or {};storage=reg.get('trackStorage') or {}
        cold=None
        if a.kind=='objects' and storage.get('mode')=='current-and-recent-with-cold-checkpoint':
            # Fixed sibling file basename, never follow an arbitrary pointer.
            if storage.get('coldHistoryFilename')=='zone-world-history.json':
                try:
                    h=json.loads((Path(a.state).parent/'zone-world-history.json').read_text(encoding='utf-8-sig'))
                    historical=(h.get('objectRegistry') or {}).get('tracks')
                    if isinstance(historical,dict):
                        merged={i:{k:x for k,x in row.items() if k!='_recentInventoryFrames'}|{'state':'not-currently-observed','currentBboxNormalized':None} for i,row in historical.items() if isinstance(row,dict)}
                        merged.update({row['id']:row for row in reg.get('tracks',[]) if row.get('id')})
                        reg['tracks']=list(merged.values());cold={'available':True,'checkpointAsOf':h.get('asOf'),'historicalOnly':True}
                except (OSError,ValueError,TypeError):pass
            if cold is None:cold={'available':False,'note':'Historical tracks temporarily unavailable; hot records are intact.'}
        state=object_epoch.project(state,boundary)
        v=query(state,a.kind,limit=a.limit,source=a.source,track_id=a.track_id,since=a.since,appearance=load_appearance(Path(a.state).parent/'zone-object-appearance.json'))
        if boundary:v['objectLearning']=object_epoch.marker(boundary)
        if cold is not None:v['objectRegistry']['historicalTrackAvailability']=cold
    except (OSError,ValueError,TypeError):v={'worldEvidenceFresh':False,'note':'World evidence unavailable; current location unknown.'}
    if a.kind in ('summary','zones'):
        try:
            occ=json.loads((Path(a.state).parent/'zone-occupancy-belief.json').read_text(encoding='utf-8-sig'))
            at=stamp(occ.get('asOf'))
            if v.get('worldEvidenceFresh') is not True or occ.get('worldEvidenceFresh') is not True or occ.get('graphVersion')!=v.get('graphVersion') or at is None or not -.5<=time.time()-at<=3:
                raise ValueError('stale or changed geometry')
            v['occupancyBelief']=occ
        except (OSError,ValueError,TypeError,AttributeError):
            v['occupancyBelief']={'available':False,'note':'Current probability evidence unavailable; do not infer empty zones.'}
    if a.kind=='objects':
        if isinstance(v.get('objectRegistry'),dict):v['objectRegistry']['detectorInventory']=detector_inventory(Path(a.state).parent,time.time(),max(1,min(int(a.limit),100)),a.source,a.track_id,boundary)
        try:
            d=json.loads((Path(a.state).parent/'florence-discovery-status.json').read_text(encoding='utf-8-sig'))
            at=stamp(d.get('updatedAt'));fresh=at is not None and -.5<=time.time()-at<=12
            latest={}
            for source,q in (d.get('lastResult') or {}).items():
                if a.source and source!=a.source:continue
                if not isinstance(q,dict) or not object_epoch.since(boundary,q.get('frameTimestamp')):continue
                t=stamp(q.get('frameTimestamp'));age=round(max(0,time.time()-t),2) if t is not None else None
                latest[source]={k:q.get(k) for k in ('frameTimestamp','candidateCount','exactTrackCount','excludedCount','elapsedSeconds','peakGB')}|{'ageSeconds':age,'proposalReceiptRecent':bool(fresh and age is not None and age<=12)}
            v['objectRegistry']['inventory']['discoveryStatus']={'workerStatusFresh':fresh,'state':d.get('state') if fresh else 'stale','reason':d.get('reason'),'latestSourceReceipts':latest,'note':'Proposal refresh age is not current object confirmation.'}
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            pass
    if a.kind=='events':
        try:
            import sqlite3
            loc=(Path(a.state).parent/'daily-event-ledger.sqlite').resolve()
            with sqlite3.connect(loc.as_uri()+'?mode=ro',uri=True,timeout=.5) as database:
                import datetime
                d=datetime.datetime.now().astimezone().date().isoformat()
                args=[d]; clause='day=?'
                if a.since and stamp(a.since) is not None:
                    clause+=' and start>=?';args.append(stamp(a.since))
                if a.source:
                    clause+=' and (source=? or source like ? or source like ?)';args.extend([a.source,a.source+',%', '%,'+a.source])
                if a.track_id:
                    clause+=' and subject=?';args.append(a.track_id)
                total=database.execute('select count(*) from events where '+clause,args).fetchone()[0]
                rows=database.execute('select body from events where '+clause+' order by start desc,id desc limit ?',args+[max(1,min(a.limit,25))]).fetchall()
                summary=database.execute('select body from summaries where day=?',(d,)).fetchone()
                m=database.execute("select value from meta where key='lastPollAt'").fetchone()
                poll=json.loads(m[0]) if m else None
                compact=json.loads(summary[0]) if summary else None
                if compact is not None:
                    compact={k:v for k,v in compact.items() if k!='groups'}|{'groupCount':len(compact.get('groups',[]))}
                v['dailyEventLog']={'day':d,'totalMatchingReports':total,'reports':[json.loads(r[0]) for r in reversed(rows)],'dailySummary':compact,'fresh':isinstance(poll,(int,float)) and 0<=time.time()-poll<=8,'lastPollAt':poll,'note':'Durable textual sensor reports, not verified personal identity or appliance activity.'}
        except (OSError,ValueError,TypeError,sqlite3.Error):
            v['dailyEventLog']={'available':False}
    if a.kind in ('summary','people','zones'):
        try:
            home=json.loads((Path(a.state).parent/'home-occupancy.json').read_text(encoding='utf-8-sig'))
            at=stamp(home.get('asOf'))
            if home.get('schema')!=1 or at is None or not -.5<=time.time()-at<=3:raise ValueError('stale')
            v['homeOccupancy']=home
        except (OSError,ValueError,TypeError,AttributeError):
            v['homeOccupancy']={'available':False,'expectedCount':None,'note':'Home occupancy evidence unavailable; no empty-home inference.'}
    print(json.dumps(v,separators=(',',':')))
if __name__=='__main__':main()
