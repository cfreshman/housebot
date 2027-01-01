"""Read-only readiness by default. Explicit --activate selects the exact single current track."""
import argparse,pathlib,json,time,datetime as dt,subprocess,sys,os
ROOT=pathlib.Path(__file__).resolve().parent
STATE=ROOT.parent.parent/'state'
OUT=STATE/'personal-avatar-candidates'
def read(p):
    try:return json.loads(p.read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):return {}
def stamp(v):
    try:return dt.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
    except Exception:return 0
def assess():
    now=time.time();room=read(STATE/'station-room.json');h=read(STATE/'person-hulls.json');g=read(STATE/'camera-registration-validity.json');health=read(STATE/'perception-health.json')
    ts=[t for t in room.get('trackedPositions',[]) if t.get('confirmed') and t.get('observationState')=='observed' and now-stamp((t.get('rigPose') or {}).get('observedAt'))<.8]
    fresh=all(health.get('sources',{}).get(s,{}).get('feedFresh') for s in ('living','kitchen'))
    valid=all(g.get('sources',{}).get(s,{}).get('validForWorldGeometry') for s in ('living','kitchen')) and now-stamp(g.get('updatedAt'))<2
    resource=health.get('ram',{}).get('availableMiB',0)>=2200 and health.get('cpu',{}).get('utilizationPct',100)<=80
    t=ts[0] if len(ts)==1 else None;rig=(t or {}).get('rigPose') or {}
    exact=bool(t and any(str(v.get('trackId'))==str(t.get('trackId')) and v.get('sourceObservationIds')==rig.get('sourceObservationIds') and v.get('registrationGenerations')==rig.get('registrationGenerations') and v.get('observedAt')==rig.get('observedAt') and v.get('mesh',{}).get('vertexCount',0)>30 for v in h.get('bodies',[])))
    return {'confirmedObservedTracks':len(ts),'selectedTrackId':str(t.get('trackId')) if t else None,'bothFeedsFresh':fresh,'bothRegistrationsValid':valid,'exactCurrentStereoHull':exact,'resourceReady':resource,'ready':bool(t and fresh and valid and exact and resource),'ramAvailableMiB':health.get('ram',{}).get('availableMiB'),'cpuPct':health.get('cpu',{}).get('utilizationPct')}
def main():
    p=argparse.ArgumentParser();p.add_argument('--activate',action='store_true');p.add_argument('--track');p.add_argument('--outfit',default='Outfit1');p.add_argument('--seconds',type=int,default=300);a=p.parse_args()
    q=assess();print(json.dumps(q),flush=True)
    if not a.activate:return 0
    if not q['ready'] or q['selectedTrackId']!=a.track or not a.outfit.isalnum() or not 10<=a.seconds<=3600:raise SystemExit('Readiness and explicit exact current track selection required')
    OUT.mkdir(parents=True,exist_ok=True);control=OUT/'active-control.json';prior=read(control)
    if prior.get('enabled') and stamp(prior.get('expiresAt'))>time.time():raise SystemExit('Existing capture active; stop first.')
    sid=dt.datetime.now(dt.timezone.utc).strftime('scan%Y%m%d%H%M%S')
    cfg={'enabled':True,'sessionId':sid,'trackId':a.track,'appearanceEpoch':a.outfit,'expiresAt':(dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=a.seconds)).isoformat()}
    tmp=control.with_suffix('.tmp');tmp.write_text(json.dumps(cfg));os.replace(tmp,control)
    with (OUT/f'{sid}.log').open('a') as log:
        proc=subprocess.Popen([sys.executable,str(ROOT/'canonical_avatar.py'),'--control',str(control),'--output',str(OUT),'--seconds',str(a.seconds),'--max-samples','60'],cwd=str(ROOT),stdout=log,stderr=subprocess.STDOUT,creationflags=0x08000000|0x00004000)
    print(json.dumps({'started':True,'sessionId':sid,'trackId':a.track,'pid':proc.pid,'control':str(control),'status':str(OUT/sid/'status.json')}),flush=True)
if __name__=='__main__':sys.exit(main())
