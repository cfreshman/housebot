from pathlib import Path
import tempfile,sys,json,hashlib,subprocess
sys.path.insert(0,str(Path(__file__).parents[1]/'tools'))
import workspace_release_transaction as w
scope=w.JARVIS_OWNER_CONTEXT_SCOPE
import ast,os
operator=Path(__file__).parents[1]/'tools/component-release.py'
syntax_node=next(x for x in ast.parse(operator.read_text()).body if isinstance(x,ast.FunctionDef) and x.name=='syntax')
ns={'workspace_release':w,'subprocess':subprocess,'os':os};exec(compile(ast.Module(body=[syntax_node],type_ignores=[]),str(operator),'exec'),ns)
for key in scope:ns['syntax'](b'module.exports={fixture:true};' if key.endswith('.cjs') else b'export const fixture=true;',key)
assert scope=={'T/bridge.mjs','T/mcp.cjs','T/HousebotConversation/owner-context.mjs'} and w.owner_names(scope)==('receiver',)
for bad in ({next(iter(scope))},scope|{'T/messages/meters.mjs'},scope|{'T/messages/desktop.mjs'}):
 try:w.owner_names(bad);raise AssertionError('scope broadened')
 except ValueError:pass
class Owner:
 def __init__(self):self.pid=1;self.events=[];self.available=True;self.fail=False
 def inspect(self,name):assert name=='receiver';return {'pid':self.pid,'owner':'same-generated-receiver'}
 def idle(self):return self.available
 def drain(self,name,expected):assert self.inspect(name)==expected;self.events.append(('drain',name));self.pid=0
 def resume(self,name,expected):assert name=='receiver' and self.pid==0;self.events.append(('resume',name));self.pid=expected['pid']+1;return self.inspect(name)
 def ready(self,name,actual):assert self.inspect(name)==actual;self.events.append(('ready',name));
 def fail_ready(self,name,actual):Owner.ready(self,name,actual);self.fail=False;self.ready=Owner.ready.__get__(self);raise RuntimeError('generated readiness failure')
with tempfile.TemporaryDirectory(prefix='station-tool-preview-fixture-') as temp:
 root=Path(temp);stage=root/'assembly';stage.mkdir();newkey='T/HousebotConversation/owner-context.mjs';old={k:(b'module.exports={version:1};\n' if k.endswith('.cjs') else b'export const version=1;\n') for k in scope if k!=newkey};new={k:(b'module.exports={version:2};\n' if k.endswith('.cjs') else b'export const version=2;\n') for k in scope};
 for k,v in old.items():p=stage/'turtle-hares'/k[2:];p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(v)
 unrelated=stage/'turtle-hares'/'control'/'untouched.mjs';unrelated.parent.mkdir(parents=True,exist_ok=True);unrelated.write_bytes(b'export const untouched=true;');manifest=stage/'assembly.json';manifest.write_bytes(w.encoded({'files':{**{k:w.digest(v) for k,v in old.items()},'T/control/untouched.mjs':w.digest(unrelated.read_bytes())}}))
 owner=Owner();folder=root/'plan1';spec=w.prepare(stage,folder,new,{'receiver':owner.inspect('receiver')});before=manifest.read_bytes();assert set(spec['files'])==scope and set(spec['owners'])=={'receiver'}
 owner.available=False
 try:w.execute(stage,folder,owner);raise AssertionError('busy accepted')
 except ValueError:pass
 assert owner.events==[] and manifest.read_bytes()==before
 owner.available=True
 check=lambda item:subprocess.run(['node','--input-type='+('commonjs' if item[0].endswith('.cjs') else 'module'),'--check'],input=item[1],check=True,capture_output=True)
 result=w.execute(stage,folder,owner,syntax=check);assert set(result)=={'receiver'} and owner.events==[('drain','receiver'),('resume','receiver'),('ready','receiver')]
 for k,v in new.items():assert w.target(stage,k).read_bytes()==v
 assert unrelated.read_bytes()==b'export const untouched=true;'
 w.execute(stage,folder,owner,rollback=True,syntax=check)
 for k,v in old.items():assert w.target(stage,k).read_bytes()==v
 assert not w.target(stage,newkey).exists() and unrelated.read_bytes()==b'export const untouched=true;'
 folder=root/'plan2';w.prepare(stage,folder,new,{'receiver':owner.inspect('receiver')});before=manifest.read_bytes();owner.ready=owner.fail_ready
 try:w.execute(stage,folder,owner,syntax=check);raise AssertionError('failure not propagated')
 except RuntimeError as e:assert 'generated readiness failure' in str(e)
 assert manifest.read_bytes()==before and owner.pid>0 and not (folder/'active.json').exists()
 for k,v in old.items():assert w.target(stage,k).read_bytes()==v
 assert not w.target(stage,newkey).exists()
 print('PASS fixed exact Jarvis three-module receiver scope, busy no mutation, additive module apply and rollback, failed readiness recovers and unrelated bytes untouched')
