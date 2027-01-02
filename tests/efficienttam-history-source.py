"""Dependency-free exact mapping and typed-source regression."""
import ast,hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def read(n):return json.loads((ROOT/n).read_bytes())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
layout=read('modules/layout.json');revisions=read('modules/revisions.json');additions=read('modules/additions.json')
pairs={'H/research/question-loop-stage/history_sensor.py':'modules/world/question-loop/history_sensor.py','T/HousebotConversation/sensory-tools.cjs':'modules/intelligence/sensory-tools.cjs'}
for name in ('efficienttam_native_clip.py','object_mask_history.py','efficienttam_worker.py'):
 pairs['H/research/question-loop-stage/'+name]='modules/world/question-loop/'+name
for key,name in pairs.items():
 p=ROOT/name
 if key in layout:assert layout[key]['file']==name and revisions[name]==sha(p)
 else:assert additions[key]==name
 if p.suffix=='.py':ast.parse(p.read_text())
 else:subprocess.run(['node','--check',str(p)],check=True)
history=(ROOT/'modules/world/question-loop/history_sensor.py').read_text()
assert history.count("kind=='object-mask-propagation'")==1 and "kind=='acoustic-localization'" in history and "kind=='object-tracks'" in history
provider=(ROOT/'modules/world/question-loop/object_mask_history.py').read_text()
assert "subprocess.run" in provider and "checkpointSha256" in provider and "newObservation=False" in provider
assert provider.index('if existing:')<provider.index('prediction,reason=native(')
print('EfficientTAM history exact mapping, existing acoustic/ByteTrack and no-residency source PASS')
