"""Independent browser microphone AEC fast lane, not an archive writer.
No playback control or global source mutation. Raw original packet remains
unchanged for async archive; derived aligned mono frames carry exact source
sample identity and explicit quality. Current verified per-source phase is
required before applying an actual echo filter.
"""
from dataclasses import dataclass
import audioop,math
import numpy as np
RATE=16000;FRAME=1280
@dataclass(frozen=True)
class BrowserFrame:
    source_id:str
    epoch:str
    first16:float
    pcm:np.ndarray
    capture_generation:int=0
    @property
    def end16(self):return self.first16+len(self.pcm)
class BrowserFrameAssembler:
    def __init__(self,source_id):
        self.source_id=source_id;self.epoch=None;self.rate=None;self.channels=None;self.next_native=None;self.sequence=None;self.converter=None;self.anchor16=None;self.produced=0;self.pending=np.empty(0,dtype="<i2");self.capture_generation=0
    def _reset(self,epoch,rate,ch,first):
        self.capture_generation+=1;self.epoch=epoch;self.rate=rate;self.channels=ch;self.next_native=first;self.sequence=None;self.converter=None;self.anchor16=first*RATE/rate;self.produced=0;self.pending=np.empty(0,dtype="<i2")
    def ingest(self,meta,body):
        if meta.get("sourceId")!=self.source_id:raise ValueError("wrong browser mic source")
        epoch=meta.get("epoch");seq=meta.get("sequence");rate=meta.get("sampleRate");ch=meta.get("channels");n=meta.get("sampleCount");first=meta.get("sampleTime")
        if not isinstance(epoch,str)or not epoch or not all(isinstance(v,int)for v in(seq,rate,ch,n,first))or not 8000<=rate<=192000 or not 1<=ch<=8 or n<1 or first<0 or len(body)!=n*ch*4:raise ValueError("invalid exact native PCM")
        original=bytes(body) # immutable owner archive branch; no disk or transport here
        gap=0;discontinuous=False
        if epoch!=self.epoch or rate!=self.rate or ch!=self.channels:self._reset(epoch,rate,ch,first)
        elif self.next_native!=first or self.sequence is not None and seq!=self.sequence+1:
            if first<self.next_native:return {"archiveNative":original,"frames":[],"status":"duplicate-or-overlap"}
            gap=first-self.next_native;discontinuous=True;self._reset(epoch,rate,ch,first)
        x=np.frombuffer(original,dtype="<f4")
        if not np.all(np.isfinite(x)):raise ValueError("nonfinite native PCM")
        mono=np.rint(np.clip(x.reshape(n,ch).mean(1),-1.,32767/32768)*32768).astype("<i2")
        converted,self.converter=audioop.ratecv(mono.tobytes(),2,1,rate,RATE,self.converter)
        v=np.frombuffer(converted,dtype="<i2");self.pending=np.concatenate((self.pending,v));frames=[]
        while len(self.pending)>=FRAME:
            q=self.pending[:FRAME].copy();self.pending=self.pending[FRAME:]
            frames.append(BrowserFrame(self.source_id,epoch,self.anchor16+self.produced,q,self.capture_generation));self.produced+=FRAME
        self.next_native=first+n;self.sequence=seq
        return {"archiveNative":original,"frames":frames,"status":"explicit-gap"if discontinuous else "contiguous","gapNativeSamples":gap}
def resolve_phase_reference(frame,prior,ref,ref_end_utc_ms,*,lead=0):
    # Prior is reference phase time, not an assumed microphone ADC wall time.
    if not prior or prior.get("sourceId")!=frame.source_id or prior.get("sourceEpoch")!=frame.epoch or not (prior.get("verifiedForSearchPrior") or prior.get("provisionalSearchPrior"))or prior.get("matchedWindows",0)<2:return None
    m=ref.metadata();gen=ref.generation
    if prior.get("endpointUid")!=m.get("endpointUid") or m.get("referenceAnchorGeneration")!=gen or not getattr(ref,"verified",False):return None
    if not isinstance(m.get("referenceEndSampleIndex"),int)or not math.isfinite(ref_end_utc_ms)or prior.get("uncertaintyMs",999)>15:return None
    phase=prior.get("referencePhaseAnchorUtcMs")
    if not isinstance(phase,(int,float))or not math.isfinite(phase):return None
    target_end=phase+frame.end16*1000/RATE
    index_end=round(m["referenceEndSampleIndex"]+(target_end-ref_end_utc_ms)*RATE/1000)+lead
    data=ref.get(index_end-len(frame.pcm),len(frame.pcm),gen)
    if data is None:return None
    return np.asarray(data,dtype="<i2"),(m["endpointUid"],gen,lead)
def confirmed(proof,frame,signature):
    return bool(proof and proof.get("sourceId")==frame.source_id and proof.get("sourceEpoch")==frame.epoch and proof.get("captureGeneration")==frame.capture_generation and proof.get("referenceSignature")==signature and proof.get("matchingWindows",0)>=2 and type(proof.get("alignmentGeneration"))is int and proof.get("currentEvidence")is True)
class BrowserAecLane:
    def __init__(self,filter_factory=None):
        self.filter_factory=filter_factory;self.bank=None;self.signature=None;self.trained=0;self.aligned_refs={};self.alignment_sources={}
    def reset(self):
        if self.bank and callable(getattr(self.bank,"close",None)):self.bank.close()
        self.bank=None;self.signature=None;self.trained=0;self.aligned_refs={};self.alignment_sources={}
    def process(self,frame,references,priors,proofs):
        """references: {physicalId:{ref,refEndUtcMs,active,verifiedSilent}}.
        Shared references are read, never closed or changed by mic sessions.
        Missing actual reference or current phase evidence -> explicit raw
        passthrough/partial, not invented clean audio."""
        raw=frame.pcm.copy();far={};sigs={};missing=[];shadow=[];self.aligned_refs={};self.alignment_sources={}
        for key,entry in references.items():
            if not entry.get("active")or entry.get("verifiedSilent"):continue
            x=resolve_phase_reference(frame,priors.get(key),entry["ref"],entry["refEndUtcMs"])
            if x is None:missing.append(key);continue
            if not confirmed(proofs.get(key),frame,x[1]):
                shadow.append(key);missing.append(key);continue
            far[key],sigs[key]=x[0],(x[1],proofs[key]["alignmentGeneration"])
        coverage="partial"if missing else "complete"
        if not far and missing:self.reset()
        if not far:return raw,{"mode":"passthrough"if missing else "silent-reference","referenceCoverage":coverage,"unavailableSources":missing,"provisionalSearchSources":shadow,"sourceId":frame.source_id,"sourceEpoch":frame.epoch}
        sig=(frame.source_id,frame.epoch,frame.capture_generation,tuple((k,sigs[k])for k in far))
        if sig!=self.signature:
            self.reset();factory=self.filter_factory
            if factory is None:
                from aec_realtime import Echo
                from aec_multireference_intercom_integrated_candidate import MultiEcho
                factory=lambda channels:Echo()if channels==1 else MultiEcho(channels)
            self.bank=factory(len(far));self.signature=sig
        data=next(iter(far.values()))if len(far)==1 else np.column_stack(list(far.values()))
        if self.filter_factory is None:
            from aec_multireference_intercom_integrated_candidate import condition_echo_inputs
            clean,_=condition_echo_inputs(self.bank,raw,data)
        else:clean=self.bank.process(raw,data)
        clean=np.asarray(clean,dtype="<i2");self.trained+=len(raw)
        if clean.shape!=raw.shape:raise ValueError("filter sample count mismatch")
        nr=float(np.sqrt(np.mean(raw.astype(float)**2)));rr=float(np.sqrt(np.mean(clean.astype(float)**2)))
        if self.trained<RATE or rr>nr*1.18+8:
            return raw,{"mode":"training-passthrough","referenceCoverage":coverage,"unavailableSources":missing,"provisionalSearchSources":shadow,"sourceId":frame.source_id,"sourceEpoch":frame.epoch}
        self.aligned_refs={k:v.copy() for k,v in far.items()}
        self.alignment_sources={k:{"mode":"aligned","referenceGeneration":sigs[k][0][1],"referenceVerified":True,"offset":sigs[k][1],"leadSamples":0,"referenceRms":float(np.sqrt(np.mean(v.astype(float)**2))),"referenceLatestRms":float(np.sqrt(np.mean(v.astype(float)**2)))} for k,v in far.items()}
        return clean,{"mode":"cancelled","referenceCoverage":coverage,"unavailableSources":missing,"provisionalSearchSources":shadow,"cancelledSources":list(far),"sourceId":frame.source_id,"sourceEpoch":frame.epoch}
if __name__=="__main__":
    from types import SimpleNamespace
    a=BrowserFrameAssembler("browser");x=np.zeros(960,dtype="<f4").tobytes();m={"sourceId":"browser","epoch":"e","sampleRate":48000,"channels":1,"sampleCount":960}
    frames=[]
    for i in range(5):
        q=a.ingest({**m,"sequence":i,"sampleTime":i*960},x);assert q["archiveNative"]==x;frames+=q["frames"]
    assert len(frames)==1 and frames[0].first16==0 and len(frames[0].pcm)==FRAME
    q=a.ingest({**m,"sequence":6,"sampleTime":5760},x);assert q["status"]=="explicit-gap"and q["gapNativeSamples"]==960
    f=BrowserFrame("browser","e",0,np.zeros(FRAME,dtype="<i2"))
    class Ref:
        generation=9;verified=True
        def metadata(self):return {"endpointUid":"rain","referenceAnchorGeneration":9,"referenceEndSampleIndex":16000}
        def get(self,start,count,generation):
            assert generation==9;return np.zeros(count,dtype="<i2")if start>=0 else None
    prior={"sourceId":"browser","sourceEpoch":"e","matchedWindows":3,"verifiedForSearchPrior":True,"endpointUid":"rain","uncertaintyMs":6,"referencePhaseAnchorUtcMs":1000}
    ref=Ref();r=resolve_phase_reference(f,prior,ref,1000);assert r is not None
    assert resolve_phase_reference(BrowserFrame("other","e",0,f.pcm),prior,ref,1000)is None
    lane=BrowserAecLane();y,v=lane.process(f,{"rain":{"active":True,"ref":ref,"refEndUtcMs":1000}},{"rain":prior},{})
    assert np.array_equal(y,f.pcm)and v["mode"]=="passthrough"and v["referenceCoverage"]=="partial"
    prior["verifiedForSearchPrior"]=False;prior["provisionalSearchPrior"]=True;prior["matchedWindows"]=2
    assert resolve_phase_reference(f,prior,ref,1000)is not None
    y,v=lane.process(f,{"rain":{"active":True,"ref":ref,"refEndUtcMs":1000}},{"rain":prior},{})
    assert np.array_equal(y,f.pcm)and v["provisionalSearchSources"]==["rain"]
    print("exact original native bytes preserved, 20ms input/80ms derived frame, explicit gap, source epoch gate, no unverified filtering passed")
