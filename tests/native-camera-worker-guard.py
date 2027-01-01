"""Generated native guard execution fixture; all process/clock/health interfaces mocked."""
import ast, contextlib, io, json, os, subprocess, sys, signal, types
from pathlib import Path
ROOT=Path(__file__).parent/"fixtures/native_camera_worker"
# Retain exact guard executable statements, replace only the checksum precondition and injected OS health/proc/clock APIs.
t=ast.parse((ROOT/'guard.py').read_text());selected=[n for n in t.body if not isinstance(n,(ast.Import,ast.ImportFrom,ast.Assert)) and not (isinstance(n,ast.FunctionDef) and n.name=='health')]
code=compile(ast.Module(body=selected,type_ignores=[]),'exact staged guard','exec')
w=ast.parse((ROOT/'telemetry.py').read_text());f=next(n for n in w.body if isinstance(n,ast.FunctionDef) and n.name=='guard_telemetry');ns={'json':json};exec(compile(ast.Module(body=[f],type_ignores=[]),'exact staged wrapper allowlist','exec'),ns);telemetry=ns['guard_telemetry']
def health(m=70,c=75):return {'memoryFreePercentage':m,'cpuIdlePercentage':c}
def actual_guard(samples, polls, moments):
    records=[];kills=[];starts=[];sample=iter(samples);ps=iter(polls);clock=iter(moments)
    class FakeChild:
        pid=12345;returncode=None
        def poll(self):
            v=next(ps);self.returncode=v;return v
        def wait(self,timeout):assert timeout==15;return -15
    child=FakeChild()
    def popen(cmd,**kw):starts.append(kw);assert kw['stdout']==subprocess.DEVNULL and kw['stderr']==subprocess.DEVNULL;return child
    osmock=types.SimpleNamespace(environ={},killpg=lambda pid,sig:kills.append((pid,sig)))
    tmock=types.SimpleNamespace(monotonic=lambda:next(clock),sleep=lambda x:None)
    spmock=types.SimpleNamespace(Popen=popen,DEVNULL=subprocess.DEVNULL)
    args=types.SimpleNamespace(argv=['fixture','browser-neutral','depth.zip','result.json','query.zip'],exit=sys.exit)
    out=io.StringIO()
    with contextlib.redirect_stdout(out):
        try:exec(code,dict(__file__=str(ROOT/'guard.py'),Path=Path,json=json,os=osmock,sys=args,signal=signal,time=tmock,subprocess=spmock,health=lambda:next(sample)))
        except SystemExit as e:assert e.code==0
    result=telemetry(out.getvalue()+json.dumps({'hypothesis':{'private':'NO'}})+'\n');assert 'private' not in json.dumps(result);return result,kills,starts
h=health();r,k,s=actual_guard([h,h,h],[0],[0]);assert r[-1]['state']=='pair-exited' and r[-1]['exitCode']==0 and not k and len(s)==1
r,k,s=actual_guard([health(29,75),h],[],[]);assert r[-1]['state']=='deferred-unhealthy' and r[-1]['reasons']==['memory-pressure'] and not s and not k
r,k,s=actual_guard([health(70,49),h],[],[]);assert r[-1]['reasons']==['cpu-idle'] and not s
r,k,s=actual_guard([h,h,health(29,75)],[None],[0,1,1]);assert r[-1]['reasons']==['memory-pressure'] and k==[(12345,signal.SIGTERM)]
r,k,s=actual_guard([h,h,health(70,49),health(70,49)],[None,None],[0,1,2,2]);assert r[-1]['reasons']==['cpu-idle'] and k==[(12345,signal.SIGTERM)]
r,k,s=actual_guard([h,h,h],[3],[0]);assert r[-1]['state']=='pair-exited' and r[-1]['exitCode']==3 and not k
r,k,s=actual_guard([h,h,h],[None],[0,121,121]);assert r[-1]['reasons']==['elapsed-time'] and k==[(12345,signal.SIGTERM)]
print('exact staged guard plus wrapper telemetry PASS: success, low-memory/cpu preflight, runtime memory/cpu, nonzero child exit, 120s timeout; only own child and sanitized numeric output')
