from pathlib import Path
import hashlib,json,subprocess,sys,tempfile,os
root=Path(__file__).resolve().parents[1]
sha=lambda b:hashlib.sha256(b).hexdigest()
prefix='T/Housebot/intercom/'
keys=[prefix+n for n in ('intercom_ambient_denoise_candidate.py','intercom_host_pcm_lane_integrated_candidate.py','reuse_streaming_enhancer.py','selective_intercom_aec_candidate.py')]
with tempfile.TemporaryDirectory(prefix='hb-reuse-scope-') as temp:
 d=Path(temp);stage=d/'installation'/'v2';home=d/'original-home';platform=d/'original-platform'
 for x in (stage,home,platform,stage.parent/'routes'):x.mkdir(parents=True)
 before={}
 for k in keys:
  if k.endswith('reuse_streaming_enhancer.py'):continue
  data=b'# generated prior\n';before[k]=sha(data);f=stage/'turtle-hares'/k[2:];f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(data)
 (stage/'assembly.json').write_text(json.dumps({'files':before,'external':{},'existingPaths':True,'unbound':[]}))
 sibling=stage/'turtle-hares/Housebot/intercom/generated-unrelated.txt';sibling.write_text('unchanged')
 def run(*args,ok=True):
  q=subprocess.run([sys.executable,'-B',str(root/'tools/component-release.py'),*args,'--stage',str(stage),'--home',str(home),'--platform',str(platform)],capture_output=True,text=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  if bool(q.returncode)==ok:raise AssertionError(q.stderr[-2000:] or q.stdout[-2000:])
  return q.stdout
 run('preview',*keys[:-1],ok=False)
 plan=json.loads(run('plan',*keys));assert plan['workerReceipts']==[] and not plan['ownerPairing'] and set(plan['files'])==set(keys)
 ident=plan['plan'];run('apply','--id',ident)
 for k in keys:
  assert (stage/'turtle-hares'/k[2:]).read_bytes()==(root/'modules/intercom'/Path(k).name).read_bytes()
 assert sibling.read_text()=='unchanged'
 run('rollback','--id',ident)
 for k in keys:
  f=stage/'turtle-hares'/k[2:]
  assert sha(f.read_bytes())==before[k] if k in before else not f.exists()
 assert sibling.read_text()=='unchanged'
 print('PASS normal exact four-file RE-USE source plan/activate/rollback zero-worker, added file removed on restore, partial scope rejected')
