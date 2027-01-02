"""Dependency-free source/mapping check for the on-demand history provider."""
import ast,hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def read(n):return json.loads((ROOT/n).read_bytes())
layout=read('modules/layout.json'); revisions=read('modules/revisions.json'); additions=read('modules/additions.json')
pairs={'H/research/question-loop-stage/history_sensor.py':'modules/world/question-loop/history_sensor.py','T/HousebotConversation/sensory-tools.cjs':'modules/intelligence/sensory-tools.cjs','H/research/question-loop-stage/acoustic_history.py':'modules/world/question-loop/acoustic_history.py','H/research/question-loop-stage/acoustic_localization.py':'modules/world/question-loop/acoustic_localization.py'}
for mapped,path in pairs.items():
 p=ROOT/path
 if mapped in layout:
  assert layout[mapped]['file']==path and revisions[path]==sha(p)
 else:
  assert additions[mapped]==path
 if p.suffix=='.py':ast.parse(p.read_text())
 else:subprocess.run(['node','--check',str(p)],check=True)
provider=(ROOT/pairs['H/research/question-loop-stage/acoustic_history.py']).read_text()
assert provider.index("shared-physical-capture-clock-not-qualified")<provider.index("from native_audio_reference import resolve")
assert "captureTime" in provider and "pyroomacoustics" in provider and "metric_provider" in provider
print("Acoustic history exact mapping and dependency-free typed route source PASS")
