import ast,types,threading,time,json
from pathlib import Path
import numpy as np
r=Path(__file__).resolve().parents[2]/'modules/native'
def clazz(n,c):s=(r/n).read_text();return next(x for x in ast.parse(s).body if isinstance(x,ast.ClassDef) and x.name==c)
class Anchor:
 uncertaintyMs=.1
 def to_utc_ms(self,x,epoch):return x/1e6
clock=types.SimpleNamespace(perf_counter_ns=lambda:5_000_000_000)
env={'threading':threading,'np':np,'time':clock,'local_qpc_wall_anchor':lambda:Anchor()}
exec(compile(ast.Module(body=[clazz('aec_wasapi_reference_parent_lease_candidate.py','RenderIdleWitness')],type_ignores=[]),'generated','exec'),env)
w=env['RenderIdleWitness']();assert not w.covers(4900);w.observe(20_000_000,49_900_000);assert w.covers(4980);assert not w.covers(5000);assert not w.covers(3000);w.revoke();assert not w.covers(4980);w.observe(20_000_000,40_000_000);assert not w.covers(3980);w.observe(20_000_000,49_900_000);assert w.covers(4980)
# exact existing aggregate method with actual native Echo generated-only, distinct inactive reference never included as PCM.
n=clazz('aec_multireference_intercom_integrated_candidate.py.in','MultiAlignedEcho'); fn=next(x for x in n.body if isinstance(x,ast.FunctionDef) and x.name=='process')
class Metrics:
 def gap(self):pass
 def offer(self,*a):return None
class Echo:
 def close(self):pass
 def process(self,*a):return a[0]
env.update(FRAME=1280,RATE=16000,Echo=Echo,MultiEcho=lambda _:Echo(),condition_echo_inputs=lambda e,n,f:(n,1),can_flush_verified_quiet=lambda *a:False)
exec(compile(ast.Module(body=[fn],type_ignores=[]),'aggregate','exec'),env)
class A:
 count=1280;last_estimate=0;confirmed=2;offset=0
 def __init__(self,ref,mode):self.ref=ref;self.mode=mode
 def prepare(self,near):return (np.ones_like(near) if self.mode=='aligned' else None),{'mode':self.mode,'referenceGeneration':1,'referenceVerified':True,'offset':0,'correlation':.4,'referenceRms':10}
q=types.SimpleNamespace(alignments={'rain:ch1':A(types.SimpleNamespace(),'aligned'),'hdmi:ch1':A(types.SimpleNamespace(idle_witness=w),'unavailable')},banks={},reference_metrics=Metrics())
near=np.ones(1280,dtype=np.int16);out,info=env['process'](q,near,4980);assert info['sources']['hdmi:ch1']['mode']=='idle-render' and 'hdmi:ch1' not in q.intercom_frame[1];assert info['referenceCoverage']=='complete'
w.revoke();_,info=env['process'](q,near,4980);assert info['referenceCoverage']=='partial'
s=(r/'aec_group_coverage_candidate.py').read_text();e={'__name__':'generated'};exec(compile(s,'group','exec'),e);g=e['GroupCoverage']('unused',{'hdmi':['hdmi:ch1']});g.active=['hdmi'];g.next=time.monotonic()+20
assert g.update({'sources':{'hdmi:ch1':{'mode':'idle-render','renderIdleVerified':True}},'referenceCoverage':'complete'})['groupReferenceCoverage']=='complete'
assert g.update({'sources':{'hdmi:ch1':{'mode':'idle-render'}},'referenceCoverage':'complete'})['groupReferenceCoverage']=='partial'
print('PASS typed idle interval clock/freshness/revocation, actual aggregate source coverage and no synthetic HDMI PCM, explicit group proof required')