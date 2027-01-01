"""Numeric comparison of V2, causal band, GTCRN measurement-only.
Explicit authorized manifest; no audio output. Compare exact same detector
probabilities and original samples; model never supplies decoder waveform.
"""
import argparse,json,pathlib,time,os,ctypes,math
os.environ.update(OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",MKL_NUM_THREADS="1")
if os.name=="nt":ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),0x4000)
import numpy as np
from openwakeword.vad import VAD
from speech_level_benchmark import load_clip,percentile
from speech_conditioned_agc import SpeechConditionedAGC,DetectorNormalizer,FRAME,RATE,db,power
from spectral_speech_measurement import BandMeasurement,GTCRNMeasurement
class Stub:
    def reset_states(self):pass
def run(manifest,model):
    detector=VAD(n_threads=1);outvad={k:VAD(n_threads=1) for k in ("raw","band","gtcrn")}
    candidates={"raw":SpeechConditionedAGC(Stub()),"band":SpeechConditionedAGC(Stub(),measurement=BandMeasurement()),"gtcrn":SpeechConditionedAGC(Stub(),measurement=GTCRNMeasurement(model))}
    result=[]
    for source in manifest["clips"]:
        x,valid=load_clip(source);rows=[]
        for w in manifest["intervals"]:
            a,b=w["start"],w["end"];i0=max(0,round((a-1.)*RATE));i1=round(b*RATE)
            if not np.all(valid[i0:i1]):rows.append({"label":w["label"],"status":"gap"});continue
            detector.reset_states();norm=DetectorNormalizer()
            for k,g in candidates.items():g.reset();outvad[k].reset_states()
            metrics={k:[] for k in candidates}
            for i in range(i0,i1-FRAME+1,FRAME):
                z=x[i:i+FRAME];p=float(detector.predict(norm.apply(z),frame_size=640))
                for k,g in candidates.items():
                    start=time.perf_counter();y=g.process(z,external_normalized_vad=p);cost=(time.perf_counter()-start)*1000
                    q=float(outvad[k].predict(y,frame_size=640))
                    if (i+FRAME/2)/RATE<a:continue
                    last=g.last
                    assert len(y)==FRAME and last["outPeak"]<=32000
                    metrics[k].append({"p":p,"q":q,"ms":cost,"speech":last["speechEstimateDbfs"],"used":last["spectralMeasurementUsed"],"gain":last["gainEndDb"],"level":db(math.sqrt(power(y))/32768),"peak":last["outPeak"]})
            record={"label":w["label"],"variants":{}}
            for k,rr in metrics.items():
                voiced=[z for z in rr if z["p"]>=.5]
                pct=lambda seq,key:round(100*sum(z[key]>=.5 for z in seq)/len(seq),2) if seq else None
                record["variants"][k]={"frames":len(rr),"detectorVadPct":pct(rr,"p"),"outputVadPct":pct(rr,"q"),"measurementUsedPctVoiced":round(100*sum(z["used"] for z in voiced)/len(voiced),2) if voiced else None,"speechEstimateDbfsP50":percentile([z["speech"] for z in voiced if z["speech"] is not None],50),"voicedOutputDbfsP50":percentile([z["level"] for z in voiced],50),"gainDbP95":percentile([z["gain"] for z in rr],95),"processingMsP50":percentile([z["ms"] for z in rr],50),"processingMsP95":percentile([z["ms"] for z in rr],95),"peak":max(z["peak"] for z in rr)}
            rows.append(record)
        result.append({"source":source["source"],"windows":rows})
        print(source["source"],rows,flush=True)
    return {"scope":"exact shared normalized detector probabilities, optional measurement only, causal trailing estimate; subset test, no independent transcript/speech separation ground truth", "sources":result}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--manifest",required=True,type=pathlib.Path);p.add_argument("--model",required=True,type=pathlib.Path);p.add_argument("--out",required=True,type=pathlib.Path);a=p.parse_args()
    a.out.write_text(json.dumps(run(json.loads(a.manifest.read_text(encoding="utf-8-sig")),a.model),indent=2))
