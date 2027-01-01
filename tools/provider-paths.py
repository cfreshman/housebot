"""Bind existing path-sensitive launchers to the assembled source, leaving all data references intact."""
import json,hashlib,os,argparse,re
from pathlib import Path
parser=argparse.ArgumentParser()
parser.add_argument('--stage',type=Path,required=True)
a=parser.parse_args()
stage=a.stage.resolve()
receipt=stage/'assembly.json'
r=json.loads(receipt.read_bytes())
if not r['existingPaths']:raise ValueError('Use a private same-host assembly')
def digest(b):return hashlib.sha256(b).hexdigest()
updates=[]
def change(key,replace):
    f=stage/('housebot' if key[0]=='H' else 'turtle-hares')/key[2:]
    before=f.read_bytes()
    if digest(before)!=r['files'][key]:raise ValueError('Resolve concurrent edit '+key)
    after=replace(before.decode('utf8'))
    if after==before.decode('utf8'):raise ValueError('Review installed input '+key)
    if f.suffix=='.py':compile(after,str(f),'exec')
    updates.append((key,f,after.encode('utf8')))
change('H/research/ipad-sensor-stage/sensor-publisher-entry.mjs',
       lambda s:"import {fileURLToPath as installedFile} from 'node:url'\n"+re.sub(
       r"script:'[^']+/browser_sensor_ingest\.py'","script:installedFile(new URL('./browser_sensor_ingest.py',import.meta.url))",s))
change('T/messages/housebot_audio_event_tap_quality_candidate.py',lambda s:re.sub(
       r"script=Path\(r'[^']+housebot\\src\\housebot\\perception'\)",
       "script=Path(__file__).resolve().parents[2]/'housebot'/'src'/'housebot'/'perception'",s))
change('H/research/sensory-cues/runner.py',lambda s:s.replace(
       "sys.path[:0]=[str(HERE),str(K),str(Q),str(N),str(ROOT/'src/housebot/runtime')]",
       "APP=HERE.parents[1]\nsys.path[:0]=[str(HERE),str(APP/'research/knowledge-ledger-stage'),str(APP/'research/question-loop-stage'),str(APP/'research/local-decision-bakeoff-stage'),str(APP/'src/housebot/runtime')]"))
for key,f,data in updates:
    r['windowsAdapters'][key]=r['files'][key]
    tmp=f.with_suffix('.update')
    tmp.write_bytes(data)
    tmp.replace(f)
    r['files'][key]=digest(data)
    print('Bound',key)
tmp=receipt.with_suffix('.pending')
tmp.write_bytes(json.dumps(r,indent=2).encode())
tmp.replace(receipt)
