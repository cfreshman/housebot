"""Private same-host adapter for runtime config paths adjacent to older launch scripts."""
import argparse,hashlib,json
from pathlib import Path

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--home',required=True,type=Path)
parser.add_argument('--stage',required=True,type=Path)
a=parser.parse_args()
prior=a.home.resolve()
stage=a.stage.resolve()
report=stage/'assembly.json'
r=json.loads(report.read_bytes())
assert r['existingPaths'] and not r.get('windowsAdapters')
home=stage/'housebot'
def digest(b):return hashlib.sha256(b).hexdigest()
changes={}
def adapt(rel,*edits):
    target=home/rel
    old=target.read_bytes()
    key='H/'+rel
    assert digest(old)==r['files'][key]
    text=old.decode('utf8')
    for src,dst in edits:
        if src not in text:raise ValueError('Review adapter for '+rel)
        text=text.replace(src,dst)
    if rel.endswith('.py'):compile(text,rel,'exec')
    changes[key]=(target,text.encode('utf8'))
def psquote(path):return "'"+path.as_posix().replace("'","''")+"'"
native=prior/'research/native-camera-stage'
dream=prior/'research/dreamer-stage'
mic=prior/'research/question-loop-stage/remote-microphones'
adapt('research/dreamer-stage/feed.py',('HERE=pathlib.Path(__file__).resolve().parent','HERE=pathlib.Path('+repr(dream.as_posix())+')'))
adapt('research/dreamer-stage/ensure-feed.ps1',('"$root\\feed.py"','"$PSScriptRoot\\feed.py"'))
adapt('research/question-loop-stage/remote-microphones/Run-RemoteMicReceiver.ps1',
      ('$cfg=Join-Path $dir ','$cfg=Join-Path '+psquote(mic)+' '))
adapt('research/native-camera-stage/Run-CameraReceiver.ps1',
      ('$cfg=Join-Path $dir ','$cfg=Join-Path '+psquote(native)+' '))
adapt('research/native-camera-stage/Run-LiveCamera.ps1',
      ('$d=$PSScriptRoot','$d='+psquote(native)),('"$d/live_camera_ingest.py"','"$PSScriptRoot/live_camera_ingest.py"'))
adapt('research/native-camera-stage/camera_ingest.py',
      ('Path(__file__).with_name("live-video-stage.json")','Path('+repr((native/'live-video-stage.json').as_posix())+')'))
adapt('research/ensure-historical-archive.ps1',("$state=Join-Path $root 'state'",'$state='+psquote(prior/'state')))
owner=prior/'state/start-camera-calibration-runtime.ps1'
content=owner.read_text(encoding='utf-8-sig')
marker='$script="$root/src/housebot/world/camera_registration_runtime.py"'
assert content.count(marker)==1
target=stage/'calibration-owner.ps1'
content=content.replace(marker,'$script='+psquote(home/'src/housebot/world/camera_registration_runtime.py'))
target.write_text(content,encoding='utf8')
r['windowsAdapters']={}
for key,(dst,body) in changes.items():
    r['windowsAdapters'][key]=r['files'][key]
    dst.write_bytes(body)
    r['files'][key]=digest(body)
tmp=report.with_suffix('.pending')
tmp.write_text(json.dumps(r,indent=2),encoding='utf8')
tmp.replace(report)
print('Verified configuration references for', len(changes),'assembled providers and the calibration supervisor')
