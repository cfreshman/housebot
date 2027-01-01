"""Single local, low-priority worker. Scans only completed Room capture sessions in its configured inbox."""
import os,sys,json,time,uuid,traceback,hashlib
from pathlib import Path
from datetime import datetime,timezone
P=Path(__file__).resolve().parent;H=P.parents[1]
sys.path.insert(0,str(H/'src/housebot/runtime'))
from perception_scheduler import exclusive_resource
def put(file,value):
 tmp=file.with_suffix('.index.tmp');tmp.write_text(json.dumps(value,allow_nan=False,indent=2));os.replace(tmp,file)
def read(path):return json.loads(path.read_bytes())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def candidates(root):
 for path in sorted(root.glob('*/session.json')):
    try:
        if str(uuid.UUID(path.parent.name))!=path.parent.name or path.resolve()!=path or path.parent.parent!=root:continue
        if (path.parent/'diagnostic-only.json').exists():continue
        meta=read(path)
        if meta.get('id')!=path.parent.name or meta.get('format')!='housebot.room-capture.v1' or meta.get('phase')!='saved':continue
        if meta.get('video') not in ('video.mp4','video.webm'):continue
        if any((path.parent/name).is_symlink() for name in ('timeline.jsonl','reconstruction',meta['video'])):continue
        result=path.parent/'reconstruction/ready.json'
        if result.exists() and read(result).get('sessionHash')==sha(path):continue
        yield path.parent
    except (OSError,ValueError):continue
def native_vio(folder):
    # Optional native metric replay. Existing visual reconstruction always remains.
    from vio_provider import replay as replay_vio
    exe=os.environ.get('HOUSEBOT_OPENVINS_REPLAY_BINARY')
    try: return replay_vio(folder,Path(exe) if exe else None)
    except Exception as exc:
        receipt=dict(provider='openvins',status='visual-fallback',reason=type(exc).__name__,mapModified=False)
        put(folder/'reconstruction/native-vio-status.json',receipt)
        return receipt
def backfill_native_vio(root):
    # Existing saved sessions with visual receipts need no additional reconstruction.
    for path in sorted(root.glob('*/session.json')):
        try:
            folder=path.parent
            if str(uuid.UUID(folder.name))!=folder.name or path.resolve()!=path or folder.parent!=root:continue
            if (folder/'diagnostic-only.json').exists():continue
            meta=read(path)
            if meta.get('id')!=folder.name or meta.get('format')!='housebot.room-capture.v1' or meta.get('phase')!='saved':continue
            out=folder/'reconstruction'
            if out.is_symlink() or not (out/'ready.json').exists() or read(out/'ready.json').get('sessionHash')!=sha(path):continue
            status=out/'native-vio-status.json'; manifest=folder/'vio-input.json'
            if status.exists():
                receipt=read(status)
                if (not manifest.exists() and receipt.get('status')=='visual-fallback') or (manifest.exists() and receipt.get('inputSha256')==sha(manifest) and not (receipt.get('status')=='provider-unavailable' and os.environ.get('HOUSEBOT_OPENVINS_REPLAY_BINARY') and Path(os.environ['HOUSEBOT_OPENVINS_REPLAY_BINARY']).is_file())):continue
            native_vio(folder)
        except (OSError,ValueError):continue
def analyze(folder,model,transform,ref,reference_hash=None):
    from scan_index import run_session
    from localize_scan import run
    from beacons import measure
    from inertial_scan import align, compare
    from phone_chirps import run as check_phone_chirps
    if (folder/'diagnostic-only.json').exists():return {'excluded':True}
    meta=read(folder/'session.json');stamp=sha(folder/'session.json')
    out=folder/'reconstruction';out.mkdir(exist_ok=True)
    if not (out/'selection.json').exists():run_session(folder)
    selection=read(out/'selection.json')
    assert selection['summary']['complete'] and selection['summary']['sourceBytes']==meta['bytes']
    assert all(sha(out/r['path'])==r['imageSha'] for r in selection['keyframes'])
    audio=measure(folder,folder/meta['video'],ref,reference_hash)
    put(out/'sound-check.json',audio)
    phone=check_phone_chirps(folder)
    imu=align(folder)
    put(out/'inertial-index.json',imu)
    current=sha(transform) if transform is not None and transform.is_file() else None
    if model is not None and model.is_dir() and current and (model/'database.db').is_file():
        track=out/'camera-track.json'
        if not track.exists() or read(track).get('transformSha')!=current:run(model,out,transform)
        data=read(track)
        assert current==sha(transform)==data['transformSha'] and not data['benchmark']
        counts=dict(tested=len(data['track']),provisional=sum(q.get('position') is not None for q in data['track']))
    else:counts={'status':'no-reference-map'}
    imu['validation']=compare(folder,imu)
    put(out/'inertial-index.json',imu)
    native_vio(folder)
    assert stamp==sha(folder/'session.json')
    put(out/'ready.json',dict(sessionHash=stamp,summary=selection['summary'],poses=counts,acoustic=audio['status'],phoneChirps=phone.get('uniqueMatches',0),inertial=dict(status=imu.get('status'),views=len(imu['views']),validation=imu['validation']),mapModified=False,utc=datetime.now(timezone.utc).isoformat()))
    return counts
def start(root,model,transform,ref,watch,reference_hash=None):
 root=root.resolve();root.mkdir(exist_ok=True)
 state=root/'index-worker.json'
 with exclusive_resource(root/'index-worker.lock') as valid:
    if not valid:raise SystemExit('A local index worker is already running')
    seen={};last=0
    def status(phase,**fields):put(state,dict(pid=os.getpid(),updatedAt=time.time(),phase=phase,**fields))
    while True:
        if time.monotonic()-last>15:status('listening');last=time.monotonic()
        backfill_native_vio(root)
        for folder in candidates(root):
            if seen.get(folder,0)>time.monotonic():continue
            status('indexing',session=folder.name)
            try:
                stats=analyze(folder,model,transform,ref,reference_hash)
                print(folder.name,stats,flush=True);status('listening',lastSession=folder.name,poses=stats)
            except Exception as e:
                status('incomplete',session=folder.name,reason=type(e).__name__)
                seen[folder]=time.monotonic()+300
                if not watch:raise
                traceback.print_exc()
        if not watch:break
        time.sleep(4)
if __name__=='__main__':
 import argparse
 args=argparse.ArgumentParser()
 args.add_argument('--root',type=Path,required=True)
 for k in ('model','transform','reference'):args.add_argument('--'+k,type=Path)
 args.add_argument('--reference-sha256')
 args.add_argument('--watch',action='store_true')
 a=args.parse_args()
 start(a.root,a.model,a.transform,a.reference,a.watch,a.reference_sha256)

