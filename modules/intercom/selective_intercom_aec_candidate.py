"""Selective intercom AEC policy and adaptive filter. No capture, network or playback.
Inputs are independently phase-aligned to this exact microphone frame by the
existing source-specific reference engine. Native whole references are never
used for default call-only mode. Output is unavailable outside an accepted call.
"""
from dataclasses import dataclass
import numpy as np
RATE=16000;FRAME=1280
@dataclass(frozen=True)
class Call:
 session_id:str
 mic_id:str
 active:bool
 accepted:bool
 role:str
 own_output_id:str|None=None
@dataclass(frozen=True)
class AlignedStem:
 destination_id:str
 source_id:str
 role:str   # call-counterfactual, call-managed-graph, whole-physical, whole-managed-graph
 call_session_id:str|None
 mic_id:str
 mic_generation:int
 mic_frame_start:int
 reference_generation:int
 alignment_generation:int
 clock_basis:str
 verified:bool
 silent:bool
 pcm:np.ndarray|None
 bundle_id:str|None=None
 lead_samples:int|None=None
def usable(r,call,gen,start):
 return (r.verified and r.mic_id==call.mic_id and r.mic_generation==gen and
         r.mic_frame_start==start and isinstance(r.reference_generation,int) and isinstance(r.alignment_generation,int) and bool(r.clock_basis) and
         (r.silent or isinstance(r.pcm,np.ndarray)and r.pcm.shape==(FRAME,)))
def select_references(call,mode,destinations,refs,gen,start):
 """Destinations from accepted room/call routing, never self-reported audio.
 Known active output with no current reference is partial, not silent."""
 if not call.active or not call.accepted or not call.session_id:return None
 if call.role not in ("host","guest") or mode not in ("call-only","all-known") or call.role=="guest" and mode!="call-only":raise ValueError("unsupported intercom mode")
 chosen=[];missing=[];digital=[]
 for dest,state in sorted(destinations.items()):
  if call.role=="guest" and dest!=call.own_output_id:continue
  active=state.get("callActive") is True if mode=="call-only" else state.get("knownPlaybackActive") is True or state.get("callActive") is True
  if not active:continue
  bindings=state.get("referenceBindings",{})
  def enrolled(r):
   b=bindings.get(r.source_id)
   return isinstance(b,dict)and b.get("role")==r.role and b.get("clockBasis")==r.clock_basis and b.get("bundleId")==r.bundle_id
  valid=[r for r in refs if r.destination_id==dest and enrolled(r) and usable(r,call,gen,start)]
  call_refs=[r for r in valid if r.role in ("call-counterfactual","call-managed-graph") and r.call_session_id==call.session_id]
  if mode=="call-only":candidates=call_refs
  else:
   physical=[r for r in valid if r.role=="whole-physical"]
   managed=[r for r in valid if r.role=="whole-managed-graph"]
   candidates=physical or managed or call_refs
   if not physical:missing.append(dest)  # digital/isolated call is not complete whole-system coverage
  if not candidates:missing.append(dest);continue
  # One contribution per physical destination. Never stack full and call stem;
  # choose a single exact reference identity for this destination.
  candidates.sort(key=lambda r:(r.role!="whole-physical",r.role!="call-counterfactual",r.source_id))
  pick=candidates[0]
  # A stereo endpoint may provide multiple independently aligned channel lanes
  # in the exact same enrolled bundle. Select that full bundle, never both
  # whole+call references, and report missing expected channels.
  selected=[r for r in candidates if r.role==pick.role and (r.bundle_id==pick.bundle_id if pick.bundle_id is not None else r.source_id==pick.source_id)]
  expected=[k for k,b in bindings.items() if b.get("role")==pick.role and (b.get("bundleId")==pick.bundle_id if pick.bundle_id is not None else k==pick.source_id)]
  if set(expected)-{r.source_id for r in selected}:missing.append(dest)
  if pick.role.endswith("managed-graph"):digital.append(dest)
  chosen.extend(r for r in selected if not r.silent)
 return chosen,sorted(set(missing)),digital
class SelectiveIntercomAEC:
 def __init__(self,filter_factory=None,denoiser=None,denoiser_factory=None):
  self.factory=filter_factory;self.denoiser=denoiser;self.denoiser_factory=denoiser_factory;self.native_denoiser=None;self.bank=None;self.signature=None;self.trained=0
 def reset(self):
  if self.bank and hasattr(self.bank,"close"):self.bank.close()
  self.bank=None;self.signature=None;self.trained=0
 def _close_denoise(self):
  if self.native_denoiser:self.native_denoiser.close();self.native_denoiser=None
 def close(self):self.reset();self._close_denoise()
 def process(self,raw,call,mode,destinations,refs,mic_generation,mic_frame_start,*,denoise=False):
  if not call.active or not call.accepted:
   self.reset();self._close_denoise();return None,{"mode":"not-in-call","microphonePublished":False}
  x=np.asarray(raw,dtype=np.int16)
  if x.shape!=(FRAME,):raise ValueError("exact microphone frame required")
  plan=select_references(call,mode,destinations,refs,mic_generation,mic_frame_start)
  if plan is None:return None,{"mode":"not-in-call","microphonePublished":False}
  chosen,missing,digital=plan
  quality={"mode":"silent-reference" if not missing else "passthrough","coverage":"partial" if missing else "complete","missingDestinations":missing,"digitalOnlyDestinations":digital,"policy":mode,"denoise":False,"microphonePublished":True}
  y=x.copy()
  if chosen:
   sig=(call.session_id,call.mic_id,mic_generation,mode,tuple((r.destination_id,r.source_id,r.role,r.reference_generation,r.alignment_generation,r.clock_basis) for r in chosen))
   if sig!=self.signature:
    self.reset();factory=self.factory
    if factory is None:
     from aec_realtime import Echo
     from aec_multireference_candidate import MultiEcho
     factory=lambda n:Echo()if n==1 else MultiEcho(n)
    self.bank=factory(len(chosen));self.signature=sig
   far=chosen[0].pcm if len(chosen)==1 else np.column_stack([r.pcm for r in chosen])
   c=np.asarray(self.bank.process(x,far),dtype=np.int16);self.trained+=FRAME
   if c.shape!=x.shape:raise ValueError("filter changed sample lattice")
   nr=float(np.sqrt(np.mean(x.astype(float)**2)));rr=float(np.sqrt(np.mean(c.astype(float)**2)))
   if self.trained>=RATE and rr<=nr*1.18+8:
    y=c;quality.update(mode="cancelled",cancelledSources=[r.source_id for r in chosen])
   else:quality["mode"]="training-passthrough"
  elif missing:self.reset() # retain learned bank only through verified silence
  if denoise:
   try:
    if self.denoiser is None and self.native_denoiser is None:
     from intercom_ambient_denoise_candidate import AmbientDenoiser
     self.native_denoiser=(self.denoiser_factory or AmbientDenoiser)()
    d=self.denoiser or self.native_denoiser
    z=np.asarray(d(y),dtype=np.int16)
    if z.shape!=y.shape:raise ValueError("denoiser changed sample lattice")
    from intercom_ambient_denoise_candidate import denoise_quality
    y=z;quality.update(denoise_quality(d))
   except (ImportError,OSError,RuntimeError):quality["denoiseUnavailable"]=True
  else:self._close_denoise()
  return y,quality
