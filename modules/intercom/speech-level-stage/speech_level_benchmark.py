"""Owner-local numeric-only VAD/level benchmark. No capture/playback/network.
Manifest identifies only explicitly authorized clips and independent label windows.
Does not output PCM, words or private file paths. Existing native VAD reused.
"""
import argparse, ast, json, math, os, pathlib, time
from collections import deque
os.environ.update(OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",MKL_NUM_THREADS="1")
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly
from openwakeword.vad import VAD
RATE=16000;N=1280;STEP=N/RATE;EPS=1e-12
def db(power):return 10*np.log10(max(EPS,float(power)))
def ac_power(x):
    x=x.astype(np.float64)/32768
    return float(np.mean((x-x.mean())**2))
class SpeechLevel:
    """Causal per-source meter; total power minus recent low-VAD background.
    Speech dBFS is an excess-power estimate, not a physical SPL or separated stem.
    Do not boost mixed audio simply because VAD indicates speech.
    """
    def __init__(self):
        self.background=deque(maxlen=100);self.voice=deque(maxlen=15);self.gain=1.
    def process(self,x,p):
        power=ac_power(x)
        noise=float(np.median(self.background)) if len(self.background)>=4 else None
        snr=db(max(EPS,power-noise)/max(EPS,noise)) if noise is not None else None
        # Prespecified level-confirmation policy; not fitted to these clips.
        active=p>=.5 and (snr is None or snr>=0)
        lvl=db(max(EPS,power-noise)) if active and noise is not None else None
        if p<.2:self.background.append(power)
        if lvl is not None:self.voice.append(lvl)
        # Experiment only: no amplification of nonvoice; smooth voiced gain
        # with exact peak cap. Real implementation should share AEC/AGC evidence.
        desired=1.
        if active:
            estimate=10**(lvl/20)*32768 if lvl is not None else math.sqrt(power)*32768
            desired=min(24.,max(1.,2970/max(1.,estimate)))
        self.gain=min(desired,self.gain+.5*(desired-self.gain)) if desired>self.gain else desired
        peak=float(np.max(np.abs(x.astype(np.float64))))
        if peak:self.gain=min(self.gain,32000/peak)
        return {"p":float(p),"rmsDbfs":db(power),"noiseDbfs":None if noise is None else db(noise),"speechDbfs":lvl,"excessSnrDb":snr,"voice":active,"gainDb":20*math.log10(max(self.gain,EPS))}
def existing_gain(root):
    # Exact class source AST, no import of application or capture code.
    tree=ast.parse((root/"messages"/"wake_word.py").read_text(encoding="utf-8-sig"))
    node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="MicGain")
    glob={"deque":deque}
    exec(compile(ast.Module(body=[node],type_ignores=[]),"<existing MicGain>","exec"),glob)
    return glob["MicGain"]()
def pcm16(path):
    if path.suffix.lower()==".wav":
        rate,x=wavfile.read(path)
    elif path.suffix.lower()==".npy":
        raise ValueError("NPY requires explicit sample rate in manifest")
    else:raise ValueError("only explicit local WAV or NPY")
    return rate,x
def load_clip(entry):
    p=pathlib.Path(entry["path"])
    if p.suffix.lower()==".npy":rate=int(entry["sampleRate"]);x=np.load(p,allow_pickle=False)
    else:rate,x=pcm16(p)
    valid=np.load(entry["validPath"],allow_pickle=False).astype(bool) if entry.get("validPath") else np.ones(len(x),dtype=bool)
    if valid.shape!=(len(x),):raise ValueError("exact sample validity shape")
    if x.ndim==2:
        # Explicit channel selection avoids destructive downmix; report basis.
        c=int(entry.get("channel",0));x=x[:,c]
    if x.ndim!=1 or not 8000<=rate<=192000 or len(x)>rate*78:raise ValueError("unexpected test window")
    if np.issubdtype(x.dtype,np.integer):
        # signed integer representations only
        if x.dtype.kind!="i":raise ValueError("signed PCM required")
        x=x.astype(np.float32)/(2**(x.dtype.itemsize*8-1))
    else:
        x=x.astype(np.float32)
        if entry.get("floatScale")=="pcm16":x=x/32768
        if not np.all(np.isfinite(x[valid])) or np.max(np.abs(x[valid]))>1.02:raise ValueError("invalid valid sample amplitude")
        x=np.where(valid,x,0.)
    if not np.all(np.isfinite(x)):raise ValueError("invalid PCM")
    g=math.gcd(rate,RATE)
    if rate!=RATE:
        if not np.all(valid):raise ValueError("pre-align validity before rate conversion")
        x=resample_poly(x,RATE//g,rate//g);valid=np.ones(len(x),dtype=bool)
    return np.rint(np.clip(x,-1,32767/32768)*32768).astype("<i2"),valid
def label_at(t,intervals):
    hits=[z["label"] for z in intervals if z["start"]<=t<z["end"]]
    return hits[0] if len(hits)==1 else "unlabeled"
def percentile(a,q):return None if not len(a) else round(float(np.percentile(a,q)),2)
def summary(rows):
    out={}
    for k in sorted(set(r["label"] for r in rows)):
        v=[r for r in rows if r["label"]==k]
        nums=lambda key:[r[key] for r in v if r.get(key) is not None]
        pct=lambda key:round(100*sum(bool(r[key]) for r in v)/len(v),2)
        out[k]={"seconds":round(len(v)*STEP,2),"n":len(v),
            "rawVadPct":pct("rawVad"),"gainVadPct":pct("gainVad"),"energyGatePct":pct("energyGate"),"speechConditionedPct":pct("voice"),"normalizedDetectorConditionedPct":pct("normalizedVoice"),
            "rawRmsDbfsP50":percentile(nums("rmsDbfs"),50),"rawRmsDbfsP90":percentile(nums("rmsDbfs"),90),
            "speechDbfsP50":percentile(nums("speechDbfs"),50),"speechDbfsP90":percentile(nums("speechDbfs"),90),
            "noiseDbfsP50":percentile(nums("noiseDbfs"),50),"excessSnrDbP50":percentile(nums("excessSnrDb"),50),
            "existingGainDbP50":percentile(nums("oldGainDb"),50),"existingGainDbP95":percentile(nums("oldGainDb"),95),
            "speechGainDbP50":percentile(nums("gainDb"),50),"speechGainDbP95":percentile(nums("gainDb"),95),"normalizedSpeechEstimateDbfsP50":percentile(nums("normalizedSpeechDbfs"),50),"normalizedDetectorSpeechGainDbP95":percentile(nums("normalizedGainDb"),95),"oldVoicedTargetDbfsP10":percentile(nums("oldVoicedTarget"),10),"oldVoicedTargetDbfsP50":percentile(nums("oldVoicedTarget"),50),"oldVoicedTargetDbfsP90":percentile(nums("oldVoicedTarget"),90),"candidateVoicedTargetDbfsP10":percentile(nums("candidateVoicedTarget"),10),"candidateVoicedTargetDbfsP50":percentile(nums("candidateVoicedTarget"),50),"candidateVoicedTargetDbfsP90":percentile(nums("candidateVoicedTarget"),90)}
    return out
def run(root,manifest,*,consensus=False):
    raw=VAD(n_threads=1);gained=VAD(n_threads=1)
    result=[];timelines=[]
    for e in manifest["clips"]:
        raw.reset_states();gained.reset_states();old=existing_gain(root);meter=SpeechLevel();normalized_meter=SpeechLevel();x,valid=load_clip(e);rows=[];in_gap=False
        start=float(e.get("startOffsetSeconds",0));st=time.monotonic()
        for off in range(0,len(x)-N+1,N):
            z=x[off:off+N];t=start+(off+N/2)/RATE
            # If provided, gaps are clock observations, not zero audio.
            if not np.all(valid[off:off+N]) or any(a<=t<b for a,b in e.get("gaps",[])):
                if not in_gap:raw.reset_states();gained.reset_states();old=existing_gain(root);meter=SpeechLevel();normalized_meter=SpeechLevel()
                in_gap=True;continue
            in_gap=False
            p=float(raw.predict(z,frame_size=640));gz=old.process(z,learn=True)
            pg=float(gained.predict(gz,frame_size=640));m=meter.process(z,p);nm=normalized_meter.process(z,max(p,pg))
            oldgain=20*math.log10(max(old.gain,EPS));sv=nm["speechDbfs"]
            rows.append({"frame":off//N,"label":label_at(t,manifest.get("intervals",[])),**m,"rawVad":p>=.5,"gainVad":pg>=.5,"energyGate":m["excessSnrDb"] is not None and m["excessSnrDb"]>=0,"oldGainDb":oldgain,"normalizedVoice":nm["voice"],"normalizedSpeechDbfs":sv,"normalizedGainDb":nm["gainDb"],"oldVoicedTarget":None if sv is None else sv+oldgain,"candidateVoicedTarget":None if sv is None else sv+nm["gainDb"]})
        timelines.append({r["frame"]:r["rawVad"] for r in rows})
        result.append({"source":e["source"],"frameSeconds":STEP,"actualAnalyzedSeconds":round(len(rows)*STEP,2),"elapsedSeconds":round(time.monotonic()-st,3),"metrics":summary(rows)})
    out={"scope":"numeric owner-local raw test clips; current VAD and AGC replicated; no source separation or calibrated SPL",
            "labels":manifest.get("labelBasis","unlabeled"),"sources":result}
    if consensus:
        # Numeric model agreement only; not independent ground truth.
        frames=sorted(i for i in set().union(*(set(t) for t in timelines)) if sum(bool(t.get(i)) for t in timelines)>=2)
        runs=[]
        for i in frames:
            if runs and i-runs[-1][1]<=2:runs[-1][1]=i
            else:runs.append([i,i])
        out["vadConsensusIntervals"]=[[round(a*STEP,3),round((b+1)*STEP,3)] for a,b in runs if b-a>=2]
    return out
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--manifest",type=pathlib.Path,required=True);p.add_argument("--repo",type=pathlib.Path,default=pathlib.Path(__file__).resolve().parents[3]);a=p.parse_args()
    m=json.loads(a.manifest.read_text(encoding="utf-8-sig"));print(json.dumps(run(a.repo,m),indent=2))



