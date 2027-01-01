import ast,types,threading,time
from pathlib import Path
import numpy as np
r=Path(__file__).resolve().parents[2]/'modules/native'
def clazz(n,c):return next(x for x in ast.parse((r/n).read_text()).body if isinstance(x,ast.ClassDef) and x.name==c)
class Anchor:
 uncertaintyMs=.001
 def to_utc_ms(self,x,epoch):return x/1e6
env={'threading':threading,'np':np,'time':time,'local_qpc_wall_anchor':lambda:Anchor()}
exec(compile(ast.Module(body=[clazz('aec_wasapi_reference_parent_lease_candidate.py','RenderIdleWitness')],type_ignores=[]),'generated','exec'),env)
W=env['RenderIdleWitness']
def init():
 w=W();now=time.perf_counter_ns();start=(now-3_000_000_000)//100;w.observe(start,(now-10_000_000)//100);return w,start,now/1e6
def signal(w,start,delay=.015):
 t=threading.Thread(target=lambda:(time.sleep(delay),w.observe(start,time.perf_counter_ns()//100)));t.start();return t
w,start,f=init();assert not w.covers(f);t=signal(w,start);beg=time.perf_counter_ns();assert w.wait_for_frame(f,beg+40_000_000,lambda:True);elapsed=(time.perf_counter_ns()-beg)/1e6;t.join();assert elapsed<80 and w.covers(f)
w,start,f=init();beg=time.perf_counter_ns();assert not w.wait_for_frame(f,beg+40_000_000,lambda:True);assert (time.perf_counter_ns()-beg)/1e6>=35
w,start,f=init();t=threading.Thread(target=lambda:(time.sleep(.008),w.revoke()));t.start();assert not w.wait_for_frame(f,time.perf_counter_ns()+40_000_000,lambda:True);t.join()
w,start,f=init();allowed=[True]
def activate():
 time.sleep(.008);allowed[0]=False;w.observe(start,time.perf_counter_ns()//100)
t=threading.Thread(target=activate);t.start();assert not w.wait_for_frame(f,time.perf_counter_ns()+40_000_000,lambda:allowed[0]);t.join()
# exact aggregate method retaining original candidate, no fabricated PCM, no pending wait by ordinary intercom caller.
n=clazz('aec_multireference_intercom_integrated_candidate.py.in','MultiAlignedEcho');fn=next(x for x in n.body if isinstance(x,ast.FunctionDef) and x.name=='process')
class Metrics:
 def gap(self):pass
 def offer(self,*a):return None
class Echo:
 def close(self):pass
 def process(self,*a):return a[0]
env.update(FRAME=1280,RATE=16000,Echo=Echo,MultiEcho=lambda _:Echo(),condition_echo_inputs=lambda e,n,f:(n.copy(),1),can_flush_verified_quiet=lambda *a:False)
exec(compile(ast.Module(body=[fn],type_ignores=[]),'aggregate','exec'),env)
class A:
 count=1280;last_estimate=0;confirmed=2;offset=0
 def __init__(self,ref,mode):self.ref=ref;self.mode=mode
 def prepare(self,near):return (np.ones_like(near) if self.mode=='aligned' else None),{'mode':self.mode,'referenceGeneration':1,'referenceVerified':True,'offset':0,'correlation':.4,'referenceRms':10}
def q(w):return types.SimpleNamespace(alignments={'rain:ch1':A(types.SimpleNamespace(),'aligned'),'hdmi:ch1':A(types.SimpleNamespace(idle_witness=w),'unavailable')},banks={},reference_metrics=Metrics())
near=np.arange(1280,dtype=np.int16)
w,start,f=init();a=q(w);beg=time.perf_counter_ns();_,i=env['process'](a,near,f);assert i['referenceCoverage']=='partial' and 'idleQualificationWaitMs' not in i['sources']['hdmi:ch1'];assert (time.perf_counter_ns()-beg)/1e6<40
w,start,f=init();a=q(w);t=signal(w,start);out,i=env['process'](a,near,f,await_idle=lambda:True);t.join();assert i['referenceCoverage']=='complete' and i['sources']['hdmi:ch1']['lateIdleQualification'];assert 'hdmi:ch1' not in a.intercom_frame[1] and np.array_equal(out,near)
w,start,f=init();a=q(w);a.alignments['rain:ch1'].mode='aligning';_,i=env['process'](a,near,f,await_idle=lambda:True);assert i['referenceCoverage']=='partial' and 'idleQualificationWaitMs' not in i['sources']['hdmi:ch1']
# Actual wake call ordering and guards (raw archive before AEC, existing gain/voice consumers afterward).
source=(r.parent/'desktop/messages/wake_word.py').read_text();assert source.index('raw_archive_tick=bool(event_tap and event_tap.offer')<source.index('candidate,aec_info=aec.process(raw,frame_end_ms,await_idle=dictation_idle_wait)')<source.index('voice_usable=bool(aec_mode=="active"')<source.index('try:data=(gain.process(cleaned')
assert 'not (intercom_raw_hook and intercom_raw_hook.active())' in source[source.index('def dictation_idle_wait():'):source.index('candidate,aec_info=aec.process(raw,frame_end_ms,await_idle=dictation_idle_wait)')]
print({'PASS':True,'conditionWaitMs':round(elapsed,2),'timeout':True,'revoke':True,'callTransition':True,'noWaitIntercom':True,'sameFrameNoFakePCM':True,'gainWakeOrderPreserved':True})