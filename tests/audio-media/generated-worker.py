import threading,time,sys,json,base64,sqlite3
class Engine:
 def _execute(self,viewer,m,body):
  if viewer!='generated-owner':return {'ok':False,'error':'denied'}
  if m['type']=='video-offer':time.sleep(16)
  return {'ok':True,'op':m['type']}
 def execute(self,viewer,m,body):
  if viewer!='generated-owner':return {'ok':False,'error':'denied'}
  return {'ok':True,'op':m['type'],'size':len(body)}
import ast
from pathlib import Path
source=Path(__file__).resolve().parents[2]/'modules/sensors/ipad-sensor/browser_sensor_ingest.py'
tree=ast.parse(source.read_text(encoding='utf8'))
selected=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and n.name=='run_worker_protocol') or (isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='MEDIA_CONTROL_OPERATIONS' for x in n.targets))]
assert len(selected)==2
exec(compile(ast.Module(body=selected,type_ignores=[]),'generated actual protocol','exec'))
print(json.dumps({'type':'worker-ready','version':2}),flush=True)
run_worker_protocol(Engine(),sys.stdin.buffer,lambda x:print(json.dumps(x),flush=True))
