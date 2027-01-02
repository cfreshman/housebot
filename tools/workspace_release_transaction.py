"""Scoped receiver+publisher transaction extension for component-release.
Only reviewed source paths; all state is outside the code transaction.
No service commands are embedded here: existing lifecycle owners are injected
by component-release integration after verified idle/ownership inspection.
"""
from pathlib import Path
import hashlib,json,os,tempfile
SCOPE=frozenset({
'T/server.mjs','T/bridge.mjs','T/mcp.cjs','T/control/dispatch.mjs','T/control/handler.mjs','T/control/handoffs.mjs','T/control/agent-messages.mjs','T/control/fleet.mjs','T/messages/desktop.mjs','T/messages/pi-agent-chat.mjs',
'T/control/receiver-transaction.mjs','T/control/conversation-principal.mjs','T/control/owner-grant-reader.mjs','T/control/owner-device-storage.mjs','T/control/owner-device-ingress.mjs','T/control/paired-device-ingress.mjs',
'H/research/housebot-app-stage/publisher-entry.mjs','H/research/housebot-app-stage/housebot-publisher.intercom-integrated.candidate.mjs','H/research/housebot-app-stage/harness-owner-provider.mjs','H/research/housebot-app-stage/incumbent-workspace.mjs','H/research/housebot-app-stage/merge-workspace-history.mjs','H/research/housebot-app-stage/owner-device-approval-provider.mjs'})
SCORE_RETIRE_SCOPE=frozenset({'T/messages/meters.mjs'})
JARVIS_OWNER_CONTEXT_SCOPE=frozenset({'T/bridge.mjs','T/mcp.cjs','T/HousebotConversation/owner-context.mjs'})
LIGHT_SCOPE=frozenset({'T/control/light-operations.mjs', 'T/control/tapo-provider.py', 'T/control/sensor-light-exchange.mjs', 'T/mcp.cjs', 'T/control/tapo-client.mjs', 'T/control/light-service.mjs', 'T/bridge.mjs', 'T/control/light-controller.mjs', 'T/control/tapo-worker.py', 'H/research/housebot-app-stage/light-controller-channel.mjs', 'H/research/housebot-app-stage/publisher-entry.mjs', 'T/control/owner-cli.cjs', 'H/research/housebot-app-stage/sensor-light-forwarder.mjs', 'T/control/receiver-light-operations.mjs'})
def owner_names(scope):
 if set(scope) in (SCOPE,LIGHT_SCOPE):return ('receiver','publisher')
 if set(scope) in (SCORE_RETIRE_SCOPE,JARVIS_OWNER_CONTEXT_SCOPE):return ('receiver',)
 raise ValueError('Exact reviewed workspace or score component scope required')
ROOTS={'H':'housebot','T':'turtle-hares'}
def digest(data):return hashlib.sha256(data).hexdigest()
def file_hash(p):return digest(p.read_bytes()) if p.is_file() else None
def checked(p,sha):
 if file_hash(p)!=sha:raise ValueError('Changed since plan: '+p.name)
def atomic(p,data):
 p.parent.mkdir(parents=True,exist_ok=True)
 fd,temp=tempfile.mkstemp(prefix='.component-',dir=p.parent)
 try:
  with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
  os.replace(temp,p)
 finally:
  if Path(temp).exists():Path(temp).unlink()
def encoded(x):return (json.dumps(x,sort_keys=True,indent=2)+'\n').encode()
def target(stage,key):
 if key not in SCOPE|SCORE_RETIRE_SCOPE|JARVIS_OWNER_CONTEXT_SCOPE|LIGHT_SCOPE:raise ValueError('Unexpected workspace component')
 root=stage/ROOTS[key[0]];p=root/key[2:]
 if not p.resolve().is_relative_to(root.resolve()) or not root.resolve().is_relative_to(stage.resolve()):raise ValueError('Workspace component escapes private assembly')
 for part in [p,*p.parents]:
  if part==stage:break
  if part.is_symlink() or getattr(part,'is_junction',lambda:False)():raise ValueError('Linked component is read-only')
 if p.resolve()!=p or p.exists() and (not p.is_file() or p.stat().st_nlink!=1):raise ValueError('Use ordinary private assembly files')
 return p
def prepare(stage,folder,bodies,owners,source_info=None):
 stage=stage.resolve();folder=folder.resolve()
 names=owner_names(bodies)
 if set(owners)!=set(names):raise ValueError('Exact owner workspace scope required')
 if folder.is_relative_to(stage):raise ValueError('Plan backup must be outside assembly')
 manifest=stage/'assembly.json';before=manifest.read_bytes();record=json.loads(before)
 folder.mkdir(parents=True,exist_ok=False)
 spec={'id':folder.name,'baseline':digest(before),'owners':owners,'files':{}}
 atomic(folder/'assembly.before.json',before)
 for k in sorted(bodies):
  p=target(stage,k);old=file_hash(p);expected=record.get('files',{}).get(k)
  if old!=expected:raise ValueError('Assembly source receipt mismatch')
  body=bodies[k];spec['files'][k]={'before':old,'after':digest(body),'prior':record.get('componentPaths',{}).get(k),**(source_info or {}).get(k,{})}
  if old is not None:atomic(folder/'prior'/k,p.read_bytes())
  atomic(folder/'next'/k,body)
 atomic(folder/'plan.json',encoded(spec));return spec

def execute(stage,folder,lifecycle,rollback=False,syntax=lambda _:None,source_check=lambda _:None):
 # Caller holds existing component-release OS lock. Never accept arbitrary
 # lifecycle commands from a release manifest; only local owner adapter.
 stage=stage.resolve();folder=folder.resolve();spec=json.loads((folder/'plan.json').read_bytes())
 names=owner_names(spec['files'])
 if set(spec['owners'])!=set(names):raise ValueError('Exact workspace scope required')
 mark=folder/('restored.json' if rollback else 'active.json')
 if mark.exists():raise ValueError('Already activated/restored')
 if rollback and not (folder/'active.json').is_file():raise ValueError('Release not active')
 manifest=stage/'assembly.json';before=manifest.read_bytes();record=json.loads(before)
 priorOwners=json.loads((folder/'active.json').read_bytes())['owners'] if rollback else spec['owners']
 if not rollback and digest(before)!=spec['baseline']:raise ValueError('Assembly changed since plan')
 inspected={name:lifecycle.inspect(name) for name in names}
 if inspected!=priorOwners:raise ValueError('Owner identity changed since plan')
 if not lifecycle.idle():raise ValueError('Owner workspace is busy')
 changes=[]
 for key,v in spec['files'].items():
  if not rollback:source_check(v)
  dest=target(stage,key);old,new=(v['after'],v['before']) if rollback else (v['before'],v['after'])
  checked(dest,old);src=folder/('prior' if rollback else 'next')/key
  if new is not None:checked(src,new);data=src.read_bytes();syntax((key,data))
  else:data=None
  changes.append((key,dest,old,new,data,dest.read_bytes() if old is not None else None))
  if new is None:record['files'].pop(key,None)
  else:record['files'][key]=new
  paths=record.setdefault('componentPaths',{})
  if rollback:
   if paths.get(key,{}).get('plan')!=spec['id']:raise ValueError('Restore newer component version first')
   if v.get('prior'):paths[key]=v['prior']
   else:paths.pop(key,None)
  else:paths[key]={'relative':key[2:],'sha':new,'plan':spec['id'],'sourceSha':v.get('sourceSha')}
 log=folder/('rollback-transaction' if rollback else 'apply-transaction');log.mkdir(exist_ok=False)
 atomic(log/'assembly.json',before);drained=[];started={};applied=[]
 try:
  # Check again immediately before any drain, not merely when plan created.
  if not lifecycle.idle():raise ValueError('Owner workspace became busy')
  for name in reversed(names):
   lifecycle.drain(name,inspected[name]);drained.append(name)
  checked(manifest,digest(before))
  for key,p,old,new,data,previous in changes:
   checked(p,old)
   if new is None:
    if not rollback or old is None:raise ValueError('Not release-owned additive source')
    p.unlink()
   elif old is None:
    p.parent.mkdir(parents=True,exist_ok=True);temporary=log/(digest(key.encode())+'.new');temporary.write_bytes(data);os.link(temporary,p);temporary.unlink()
   else:atomic(p,data)
   applied.append((p,previous,new))
  atomic(manifest,encoded(record))
  for name in names:
   started[name]=lifecycle.resume(name,inspected[name]);lifecycle.ready(name,started[name])
  for _,p,_,new,_,_ in changes:checked(p,new)
  atomic(mark,encoded({'owners':started,'manifest':file_hash(manifest)}));return started
 except BaseException:
  for name in reversed(names):
   if name in started:lifecycle.drain(name,started[name])
  for p,previous,post in reversed(applied):
   checked(p,post)
   if previous is None:p.unlink()
   else:atomic(p,previous)
  if applied:atomic(manifest,before)
  recovered={}
  for name in names:
   if name in drained:recovered[name]=lifecycle.resume(name,inspected[name]);lifecycle.ready(name,recovered[name])
  atomic(log/'recovered.json',encoded(recovered));raise
