"""Neutral durable world checkpoint replay; argument is an inert assembled install."""
import sys,pathlib,json,time,tempfile,copy,hashlib,datetime as dt
from unittest.mock import patch
P=pathlib.Path(sys.argv[1]).resolve();sys.path.insert(0,str(P/'housebot/src/housebot/world'))
import zone_world,zone_query,object_registry
iso=lambda t:dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat()
with tempfile.TemporaryDirectory(prefix='hb-world-durable-') as root:
 root=pathlib.Path(root);history=root/'zone-world-history.json';now=1000.;track={'id':'neutral','source':'fixture','state':'not-currently-observed','currentBboxNormalized':None,'firstModelObservedAt':iso(10),'lastModelObservedAt':iso(90),'lastSeenAt':iso(90),'lastModelAgeSeconds':10.0,'modelObservations':2}
 record={'schema':1,'asOf':iso(100),'heatmaps':{},'routes':{},'recentEvents':[],'objectRegistry':{'tracks':{'neutral':track},'nodes':{},'links':{},'semanticCandidates':{},'structuralCandidates':{},'inventoryStatus':{},'inventoryRetention':{}}};history.write_text(json.dumps(record),encoding='utf8');original=history.read_bytes();w=zone_world.WorldModel(root,history_path=history)
 assert w.checkpoint() is False and history.read_bytes()==original
 row=w.object_registry.public_tracks(now)[0];assert row['lastModelAgeSeconds']==910.;assert 'lastModelAgeSeconds' not in w.object_registry.tracks['neutral'];
 state={'asOf':iso(now),'worldEvidenceFresh':False,'graph':{},'objectRegistry':{'tracks':[track]}};q=zone_query.query(state,'objects',now=now,limit=12);assert q['objectRegistry']['tracks'][0]['lastModelAgeSeconds']==910.
 h=zone_world.recent_projection([dict(track,state='observed-2d')],history,now);assert h['tracks'][0]['lastModelAgeSeconds']==910.
 # Real durable evidence changes; a denied write must not move the committed snapshot.
 w.object_registry.tracks['neutral']['lastModelObservedAt']=iso(110);w.object_registry.tracks['neutral']['lastSeenAt']=iso(110);w.object_registry.tracks['neutral']['modelObservations']=3
 with patch.object(zone_world,'atomic',return_value=False):assert w.checkpoint() is False
 assert history.read_bytes()==original;assert w.checkpoint() is True
 updated=json.loads(history.read_bytes());assert updated['objectRegistry']['tracks']['neutral']['modelObservations']==3;assert 'lastModelAgeSeconds' not in updated['objectRegistry']['tracks']['neutral'];assert updated['asOf']!=record['asOf']
 recovered=zone_world.WorldModel(root,history_path=history);assert recovered.checkpoint() is False;assert recovered.object_registry.public_tracks(now)[0]['lastModelAgeSeconds']==890.;assert recovered.object_registry.tracks['neutral']['modelObservations']==3
 print(json.dumps({'neutralOldCheckpointUnchanged':True,'queryAge':910,'hotAge':910,'deniedWriteRetries':True,'newObservationDurable':True,'restartAge':890,'oldCheckpointAsOfRetainedUntilChange':True}),flush=True)
