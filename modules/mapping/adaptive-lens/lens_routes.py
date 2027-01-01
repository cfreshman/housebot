"""Source/mode-specific method learning from actual optical transition receipts."""
import json,math
from pathlib import Path

def learn(paths):
 history={};intent={};fallback={};times=[];seen=set();pending={}
 for path in paths:
  try:lines=Path(path).read_text().splitlines()[-300:]
  except OSError:continue
  for line in lines:
   try:q=json.loads(line);s=q.get('source');kind=q.get('kind');target=str(q.get('requestedMode'));key=(s,target)
   except (ValueError,TypeError):continue
   dedup=(q.get('at'),kind,s,target)
   if dedup in seen:continue
   seen.add(dedup)
   if kind=='adaptive-route' and q.get('method')=='stop-start':fallback[key]=f'{s}:{q.get('previousMode')}->{target}'
   if kind=='lens-command-intent':intent[key]=(str(q.get('previousMode')),q.get('at'))
   if kind=='hot-lens-verification-failed' and key in intent:
    prev,_=intent[key];route=f'{s}:{prev}->{target}';v=history.setdefault(route,{'hotFailures':0,'hotSuccesses':0,'stopStartMs':[],'hotMs':[]});v['hotFailures']+=1;v['lastHotResult']='failed-optical-verification';v['lastHotElapsedMs']=q.get('elapsedMs');v['lastHotAt']=q.get('at');fallback[key]=route
   elif kind=='hot-lens-settled' and key in intent:
    prev,_=intent[key];route=f'{s}:{prev}->{target}';v=history.setdefault(route,{'hotFailures':0,'hotSuccesses':0,'stopStartMs':[],'hotMs':[]});v['hotSuccesses']+=1;v['lastHotResult']='verified';v['lastHotAt']=q.get('at');x=q.get('firstFreshMs');
    if isinstance(x,(int,float)) and 0<x<20000:v['hotMs'].append(x);pending[(s,target,q.get('epoch'))]=x/1000
   elif kind=='lens-settled':
    x=q.get('firstFreshMs');route=fallback.pop(key,None)
    if route and isinstance(x,(int,float)) and 0<x<20000:history.setdefault(route,{'hotFailures':0,'hotSuccesses':0,'stopStartMs':[],'hotMs':[]})['stopStartMs'].append(x);pending[(s,target,q.get('epoch'))]=x/1000
    elif isinstance(x,(int,float)) and 0<x<20000:pending[(s,target,q.get('epoch'))]=x/1000
   elif kind=='adaptive-switch':
    v=pending.pop((s,target,q.get('epoch')),None)
    if v is not None:times.append(v)
 return history,times

def method(history,source,previous,target):
 q=history.get(f'{source}:{previous}->{target}',{})
 return 'stop-start' if q.get('lastHotResult')=='failed-optical-verification' and (q.get('stopStartMs') or (q.get('lastHotElapsedMs') or 0)>=5000) else 'hot-probe'


