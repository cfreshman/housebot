"""Verify and checkpoint existing files only. No media, controls or settings written."""
from pathlib import Path
import json,hashlib,sys,statistics
P=Path(__file__).resolve().parent
H=P.parents[1]; f=H/'state'/'room-captures'/sys.argv[1]
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
s=read(f/'session.json')
t=[json.loads(v) for v in (f/'timeline.jsonl').read_bytes().splitlines()]
assert len(t)==s['next'] and s['phase']=='interrupted' and t[-1]['record']['end']
with (f/'video.mp4').open('rb') as fp:
 for i,q in enumerate(t):
  assert fp.tell()==q['offset'] and q['record']['seq']==i
  assert hashlib.sha256(fp.read(q['length'])).hexdigest()==q['sha256']
 assert fp.tell()==s['bytes']
events=[v for r in t for v in r['record']['events']]
started=next(v[1] for v in events if v[0]=='recorder-start')
history=[(v[0],round((v[1]-started)/1000,3),v[2]) for v in events if v[0].startswith(('track-','visibility','speaker-','stop-request','recorder-stop'))]
out=f/'reconstruction'
track=read(out/'camera-track.json')
selection=read(out/'selection.json')
assert not track['benchmark'] and len(track['track'])==len(selection['keyframes'])
assert all(sha(out/q['path'])==q['imageSha'] for q in selection['keyframes'])
accepted=[(v['t'],v['evidence']['testInliers'],v['evidence']['allTestMedianPx']) for v in track['track'] if v['position'] is not None]
r=dict(id=s['id'],sourceHash=sha(f/'video.mp4'),confirmedBytes=s['bytes'],records=len(t),nonemptyVideoChunks=sum(q['record']['split']==0 and q['length']>0 for q in t),
       lastEncodedEventS=(max(q['record']['mono'] for q in t if q['length']>0)-started)/1000,events=history,firstRawFileIntact=True,
       decoder=selection['summary'],selected=len(track['track']),accepted=accepted,mapModified=False,metricPoseVerified=False,
       cause='Both tracks muted after 16.5s; subsequent preview events without encoded payload. No evidence of missing committed bytes. Mute trigger is unknown.',
       release=read(P/'static-apply.json'),owner=read(P/'box-result.json'),tests=read(P/'release.json')['proofs'],
       pending=['Resume recorder automatically after confirmed post-mute stall using independent media segments. Do not concatenate independently initialized MP4 containers blindly.',
        'Owner map code in spatial-room-devices-20261231 staged only. Re-run real inventory/labels with Core profile schema, long names, guest isolation and mobile layout before scoped release.',
        'No physical iPhone LAN speed or direct-path acoustic range established. Do not infer distance from the strongest echo.'])
(P/'checkpoint.json').write_text(json.dumps(r,indent=2))
print('take',s['bytes'],len(t),selection['summary']['decodedFrames'],len(track['track']),len(accepted),r['lastEncodedEventS'],history)

