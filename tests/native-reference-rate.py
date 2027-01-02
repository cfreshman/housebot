"""Generated-only, portable native SpeexDSP reference-rate regression.

Use --source-only for the dependency-free integrity and scope check.
Use --library PATH for the actual standard native A/B and streaming checks.
No input or output PCM is retained, no audio devices are accessed.
"""
import argparse, ast, ctypes as C, hashlib, json, math, os, sys, time
from pathlib import Path
from fractions import Fraction
ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "modules/native"
AEC = NATIVE / "aec_multireference_intercom_integrated_candidate.py.in"
WAKE = ROOT / "modules/desktop/messages/wake_word.py"
RATE_SOURCE = NATIVE / "qualified_reference_rate.py"
KEYS = {
    "T/messages/wake_word.py",
    "T/work/aec_multireference_intercom_integrated_candidate.py",
    "T/work/qualified_reference_rate.py",
}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def source_check():
    layout=json.loads((ROOT/"modules/layout.json").read_bytes())
    revisions=json.loads((ROOT/"modules/revisions.json").read_bytes())
    for key in KEYS:
        row=layout[key];p=ROOT/row["file"]
        assert sha(p)==revisions.get(row["file"],row["sha"])
        ast.parse(p.read_text(encoding="utf-8"))
    assert layout["T/work/qualified_reference_rate.py"]["added"] is True
    op=ast.parse((ROOT/"tools/component-release.py").read_text(encoding="utf-8"))
    scope=next(n for n in op.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="AEC_RATE" for t in n.targets))
    assert ast.literal_eval(scope.value)==KEYS
    module=ast.parse(AEC.read_text(encoding="utf-8"))
    multi=next(n for n in module.body if isinstance(n,ast.ClassDef) and n.name=="MultiAlignedEcho")
    assert {"configure_reference_rate","set_reference_rate_capture","reset_capture","process"}<={n.name for n in multi.body if isinstance(n,ast.FunctionDef)}
    return {"mappedSources":sorted(KEYS),"componentScope":"AEC_RATE","sourceDigests":[sha(AEC),sha(WAKE),sha(RATE_SOURCE)]}

def native_check(library):
    # Import only generated-fixture dependencies and exact reviewed filter
    # definitions. Substitute only the supplied native library path: not the
    # algorithm, conditioning, channels, sample rate or frame length.
    global np,signal,RATE,FRAME,DLL,Cursor,QualifiedReferenceRates,F,basis,MultiEcho,condition_echo_inputs
    for k in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS"):os.environ[k]="1"
    import numpy as np
    from scipy import signal
    sys.path.insert(0,str(NATIVE))
    from speex_echo_local import Echo,RATE,FRAME
    from qualified_reference_rate import Cursor,QualifiedReferenceRates,F,basis
    DLL=library.resolve();assert DLL.is_file()
    tree=ast.parse(AEC.read_text(encoding="utf-8"))
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="MultiEcho")
    init=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=="__init__")
    load=[n for n in init.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Attribute) and t.attr=="lib" for t in n.targets)]
    assert len(load)==1 and isinstance(load[0].value,ast.Call) and isinstance(load[0].value.func,ast.Attribute) and load[0].value.func.attr=="CDLL"
    load[0].value=ast.parse("C.CDLL(str(DLL))",mode="eval").body
    ns={"C":C,"Path":Path,"np":np,"Echo":Echo,"RATE":RATE,"FRAME":FRAME,"DLL":DLL}
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="condition_echo_inputs")
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls,fn],type_ignores=[])),str(AEC),"exec"),ns)
    MultiEcho=ns["MultiEcho"];condition_echo_inputs=ns["condition_echo_inputs"]
    lib=C.CDLL(str(DLL));start=time.monotonic()
    cases=[fixture(lib,ppm) for ppm in (0,25,-25,100,-100)]
    zero=cases[0]["results"]
    assert abs(zero["fixed"]["knownFarOnlyErleDb"]-zero["fractional"]["knownFarOnlyErleDb"])<.1
    for c in cases[1:]:
        a,b=c["results"]["fixed"],c["results"]["fractional"]
        assert b["knownFarOnlyErleDb"]>20 and min(b["bandErleDb"])>20
        assert b["knownFarOnlyErleDb"]>a["knownFarOnlyErleDb"]+10
        assert abs(b["nearEndTransfer"]-1)<.02 and b["nearEndErrorRms"]<100
    return {"librarySha256":sha(DLL),"generatedDriftCases":cases,**stream_test(lib),"elapsedSeconds":time.monotonic()-start}

class Ring:
    def __init__(self,x):self.x=np.asarray(x,np.int16);self.end=len(x);self.generation=2
    def get(self,start,count,generation):
        if generation!=self.generation or start<0 or start+count>self.end:return None
        return self.x[start:start+count]

def source(i,gen=2):
    return {"referenceGeneration":gen,"endpointUid":"fixture-render","heldOffset":0,"heldLeadSamples":0,"micSampleCount":(i+1)*F,"referenceVerified":True,"mode":"aligned"}

def pcm(x):return np.rint(np.clip(x,-32768,32767)).astype(np.int16)
def reduction(a,b):return float(10*np.log10(np.mean(a.astype(float)**2)/max(1e-15,np.mean(b.astype(float)**2))))

def convert(lib,x,ratio,n):
    assert n%F==0
    refs=[Ring(x[:,i]) for i in range(2)]
    cursors=[Cursor(lib,("fixture",i),source(0),ratio) for i in range(2)]
    try:
        y=[];consumed=[0,0]
        for i in range(n//F):
            frames=[]
            for j,c in enumerate(cursors):
                out,count=c.step(refs[j],source(i),ratio);consumed[j]+=count;frames.append(out)
            y.append(np.column_stack(frames))
        result=np.concatenate(y);assert len(result)==n
        assert all(c.index==consumed[j] for j,c in enumerate(cursors))
        return result,{"inputConsumed":consumed,"outputSamples":n}
    finally:
        for c in cursors:c.close()

def fixture(lib,ppm,duration=24):
    rng=np.random.default_rng(992);n=duration*RATE;t=np.arange(n+2*RATE)/RATE
    # Independent band-limited generated render signals and near-end noise.
    x=np.column_stack([signal.sosfilt(signal.butter(4,[250,4300],btype="bandpass",fs=RATE,output="sos"),rng.normal(size=len(t)))*2200*(.5+.5*np.sin(2*np.pi*(.9+i*.13)*t)**2) for i in range(2)])
    ratio=Fraction(1+ppm/1e6).limit_denominator(100000)
    render=pcm(signal.resample_poly(x,ratio.numerator,ratio.denominator,axis=0))
    truth=pcm(x[:n]);baseline=render[:n];corrected,clock=convert(lib,render,1+ppm/1e6,n)
    h=np.zeros((210,2));h[[24,51,89,151],0]=[.30,.18,-.09,.05];h[[31,66,113,198],1]=[.26,-.12,.08,.035]
    echo=np.sum([signal.lfilter(h[:,i],[1.],truth[:,i].astype(float)) for i in range(2)],axis=0)
    near=signal.sosfilt(signal.butter(4,[300,3600],btype="bandpass",fs=RATE,output="sos"),rng.normal(size=n))*1350
    active=np.zeros(n,bool);active[5*RATE:7*RATE]=True;active[12*RATE:14*RATE]=True;active[18*RATE:20*RATE]=True
    near*=active;mic=pcm(echo+near);results={}
    for mode,far in (("fixed",baseline),("fractional",corrected)):
        filt=MultiEcho(2)
        try:y=np.concatenate([condition_echo_inputs(filt,mic[i:i+F],far[i:i+F])[0] for i in range(0,n,F)])
        finally:filt.close()
        tail=np.arange(n)>=4*RATE;quiet=tail&~active;talk=tail&active;bands=[]
        for lo,hi in ((300,1000),(1000,2200),(2200,4000)):
            sos=signal.butter(4,[lo,hi],btype="bandpass",fs=RATE,output="sos")
            bands.append(reduction(signal.sosfilt(sos,echo)[quiet],signal.sosfilt(sos,y)[quiet]))
        results[mode]={"knownFarOnlyErleDb":reduction(echo[quiet],y[quiet]),"bandErleDb":bands,"nearEndTransfer":float(np.dot(y[talk].astype(float),near[talk])/np.dot(near[talk],near[talk])),"nearEndErrorRms":float(np.sqrt(np.mean((y[talk]-near[talk])**2)))}
    return {"ppm":ppm,"clock":clock,"results":results}

def stream_test(lib):
    x=pcm(np.random.default_rng(8937).normal(size=F*20)*1000)
    ref=Ring(x);c=Cursor(lib,("fixture",),source(0),1.0);seq=[]
    try:
        identity=c.native.state
        for i,ratio in enumerate((1.,1.0000250540434399,.999971234234,1.000003456789,1.000081234567,1.)):
            v,n=c.step(ref,source(i),ratio);assert c.native.state==identity;seq.append((c.index,n,len(v)))
        assert all(y[0]>x[0] for x,y in zip(seq,seq[1:]))
    finally:c.close()
    # Explicit generated rate receipt, not actual clock evidence. Tests policy
    # continuity and real native state; NativeClockAlignment is unchanged.
    mic={"epoch":1,"session":"generated"};capture={"processedAnchor":mic};q=QualifiedReferenceRates({"x":ref},ROOT/"nonexistent-generated-hub.json",{"x":("box-qpc",None,None)},"fixture",lib)
    q.proofs=lambda *args:None;s=source(0);q.latest={"x":(basis(s,mic),{"ratio":1.000025,"relativeRateWidthPpm":0.0})}
    m={"x":s};assert not q.prepare({"x":x[:F]},m,capture);assert m["x"]["referenceRateCorrection"]["state"]=="measured";identity=q.cursors["x"].native.state
    q.latest={};s=source(1);m={"x":s};assert not q.prepare({"x":x[F:2*F]},m,capture);assert m["x"]["referenceRateCorrection"]["state"]=="held-qualified" and q.cursors["x"].native.state==identity
    ref.generation=3;s=source(2,3);m={"x":s};assert q.prepare({"x":x[2*F:3*F]},m,capture)=={"x"};assert not q.cursors
    q.reset()
    return {"dynamicNativeStateAndConsumption":seq,"sameBasisHoldAndEpochReset":True}

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);m=parser.add_mutually_exclusive_group(required=True)
    m.add_argument("--source-only",action="store_true");m.add_argument("--library",type=Path)
    args=parser.parse_args();result=source_check()
    if args.library:result.update(native_check(args.library))
    print(json.dumps(result,allow_nan=False))
