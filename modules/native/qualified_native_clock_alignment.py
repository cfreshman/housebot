"""Source-only exact native sample-clock composition. No audio I/O.
Hub->endpoint affine fits are independent clocks with chronological holdout.
Acoustic path delay remains waveform-validated; clock proof cannot invent it.
"""
import math
from collections import deque
from shared_sample_clock_evidence import rate_evidence
F=1280
def number(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def positive(x):return number(x) and x>0
def interval(rate,ppm):
 if not positive(rate) or not number(ppm) or not 0<=ppm<=500:raise ValueError('unqualified rate')
 return rate*(1-ppm/1e6),rate*(1+ppm/1e6)
def affine(fit,hub_now):
 if fit.get('state')!='bounded' or fit.get('heldout',0)<10 or not all(number(fit.get(k)) for k in ('hub','localLow','localHigh','slopeLo','slopeHi')):raise ValueError('affine proof incomplete')
 if abs(fit['hub']-hub_now)>1500 or not .995<fit['slopeLo']<=fit['slopeHi']<1.005 or fit['localLow']>fit['localHigh']:raise ValueError('affine proof stale/invalid')
 return fit
def inverse(fit,local_lo,local_hi):
 t=[fit['hub']+(a-b)/c for a in (local_lo,local_hi) for b in (fit['localLow'],fit['localHigh']) for c in (fit['slopeLo'],fit['slopeHi'])]
 return min(t),max(t)
def forward(fit,hub_lo,hub_hi):
 t=[a+(b-fit['hub'])*c for a in (fit['localLow'],fit['localHigh']) for b in (hub_lo,hub_hi) for c in (fit['slopeLo'],fit['slopeHi'])]
 return min(t),max(t)
def microphone(info):
 c=info['captureClock'];z=c['processedAnchor']
 if c['state']!='measured' or c.get('basis')!='native WASAPI device position/QPC' or c.get('holdoutPoints',0)<10 or z.get('valid') is not True or z.get('epoch')!=c.get('streamEpoch') or z.get('sourceTimestampErrorPackets')!=0:raise ValueError('native ADC proof incomplete')
 counts={s.get('micSampleCount') for s in info['sources'].values() if type(s.get('micSampleCount')) is int}
 if len(counts)!=1:raise ValueError('AEC sample identity unavailable')
 count=next(iter(counts));output=z['outputSampleStart']
 if type(output)is not int or type(z.get('qpcEndNs')) is not int or type(z.get('nativeSampleEnd')) is not int:raise ValueError('native ADC anchor missing')
 return {'epoch':z['epoch'],'qpcEndNs':z['qpcEndNs'],'outputSampleEnd':output+F,'aecSampleEnd':count,'aecOffset':count-output-F,'interval':interval(c['samplesPerQpcSecond'],c['empiricalRateUncertaintyPpm'])}
def native_source(s):
 gen=s.get('referenceGeneration');idx=s.get('referenceEndSampleIndex')
 if s.get('referenceVerified') is not True or type(gen)is not int or gen!=s.get('referenceAnchorGeneration') or type(idx)is not int or idx<0:raise ValueError('source anchor identity')
 return gen,idx
class NativeClockAlignment:
 def __init__(self):self.rates={};self.mic_identity=None
 def observe_local_rate(self,source,s):
  gen,idx=native_source(s);ns=s.get('referenceEndQpcNs')
  if type(ns)is not int:raise ValueError('local QPC absent')
  key=(source,gen,s.get('endpointUid'))
  if key not in self.rates:self.rates[key]=deque(maxlen=768)
  d=self.rates[key]
  if d and idx<d[-1][0]:d.clear()
  if not d or idx>d[-1][0]:d.append((idx,ns))
  if len(d)<2:return {'state':'unavailable'}
  i0,t0=d[0];return rate_evidence([((t-t0)/1e9,i-i0)for i,t in d],16000)
 def observe_group_rate(self,source,s):
  gen,idx=native_source(s);ns=s.get('referenceEndHubNs');rev=s.get('groupRevision');ep=s.get('groupEpoch')
  if type(ns)is not int or type(rev)is not int or type(ep)is not int or not s.get('endpointUid'):raise ValueError('group native anchor absent')
  key=(source,gen,s['endpointUid'],rev,ep)
  if key not in self.rates:self.rates[key]=deque(maxlen=768)
  d=self.rates[key]
  # A delayed consumer may replay an older valid anchor in the same generation.
  # Ignore old samples; a changed generation/epoch already uses a new identity.
  if d and (idx<d[-1][0] or ns<d[-1][1]):return rate_evidence([((t-d[0][1])/1e9,i-d[0][0])for i,t in d],16000)
  if d and (idx==d[-1][0])!=(ns==d[-1][1]):d.clear()
  if not d or idx>d[-1][0]:d.append((idx,ns))
  if len(d)<2:return {'state':'unavailable'}
  i0,t0=d[0];return rate_evidence([((t-t0)/1e9,i-i0)for i,t in d],16000)
 def verify(self,info,source,s,*,domain,source_affine=None,box_affine=None,hub_now=None,peer_pair=None):
  try:
   mic=microphone(info);gen,idx=native_source(s)
   # Original processed near-end block must advance on the same actual ADC
   # epoch/lattice; changed epoch/offset is exposed to caller as a new basis.
   identity=(mic['epoch'],mic['aecOffset'])
   if self.mic_identity!=identity:self.mic_identity=identity
   if domain=='box-qpc':
    proof=self.observe_local_rate(source,s)
    ns=s['referenceEndQpcNs'];phase=(ns/1e6,ns/1e6);slope=(1.,1.)
   elif domain=='group-hub':
    # Group post-render packets already map their endpoint clock to hub.
    # No paired stereo assumption; use exact current endpoint and generation.
    proof=self.observe_group_rate(source,s)
    box=affine(box_affine,hub_now)
    ns=s['referenceEndHubNs'];u=s.get('groupClockUncertaintyMs')
    if not number(u) or not 0<=u<=6:raise ValueError('unqualified group-clock uncertainty')
    phase=forward(box,ns/1e6-u,ns/1e6+u)
    slope=(1/box['slopeHi'],1/box['slopeLo'])
   elif domain=='remote-native':
    if peer_pair is None:raise ValueError('paired native identity absent')
    g2,i2=native_source(peer_pair)
    if (g2,i2)!=(gen,idx) or s['endpointUid']!=peer_pair['endpointUid'] or {s.get('physicalChannel'),peer_pair.get('physicalChannel')}!={'front-left','front-right'} or s.get('referencePairGeneration')!=gen or peer_pair.get('referencePairGeneration')!=gen:raise ValueError('remote stereo epoch mismatch')
    if s.get('referenceEndRainNs')!=peer_pair.get('referenceEndRainNs') or s.get('nativeSampleRateEvidence')!=peer_pair.get('nativeSampleRateEvidence'):raise ValueError('remote anchor mismatch')
    proof=s['nativeSampleRateEvidence'];u=s.get('nativeClockUncertaintyMs');ns=s.get('referenceEndRainNs')
    if proof.get('referencePairGeneration')!=gen or type(ns)is not int or not number(u) or not 0<=u<=3:raise ValueError('native phase uncertainty unavailable')
    remote=affine(source_affine,hub_now);box=affine(box_affine,hub_now)
    h=inverse(remote,ns/1e6-u,ns/1e6+u);phase=forward(box,*h)
    slope=(remote['slopeLo']/box['slopeHi'],remote['slopeHi']/box['slopeLo'])
   else:raise ValueError('source clock domain not proven')
   if proof.get('state')!='measured' or proof.get('holdoutPoints',0)<10:raise ValueError('reference rate unavailable')
   a,b=interval(proof['rate'],proof['empiricalRateUncertaintyPpm']);c,d=mic['interval'];lo=a*slope[0]/d;hi=b*slope[1]/c
   if not .995<lo<=hi<1.005:raise ValueError('relative rate invalid')
   # Clock range refers to endpoint reference capture, not acoustic emission.
   # Never substitute the latest reference for an older requested PCM range.
   off=s.get('heldOffset');lead=s.get('heldLeadSamples')
   causal=(s.get('mode')=='aligned' and type(off)is int and type(lead)is int and s.get('alignmentConfirmations',0)>=1 and (domain!='remote-native' or s.get('nativeTimingShadowAgreement') is True))
   return {'state':'measured','source':source,'sourceGeneration':gen,'micEpoch':mic['epoch'],'micAecOffset':mic['aecOffset'],'micSampleEnd':mic['aecSampleEnd'],'referenceSampleEnd':idx,'relativeRateLo':lo,'relativeRateHi':hi,'ratio':(lo+hi)/2,'relativeRateWidthPpm':(hi-lo)*1e6,'referenceToMicEndpointMs':[(v-mic['qpcEndNs']/1e6)for v in phase],'phaseUncertaintyMs':(phase[1]-phase[0])/2,'waveformBasisEligible':causal,'heldOffset':off,'heldLeadSamples':lead,'acousticDelay':'waveform path only; not inferred from endpoint times'}
  except (KeyError,ValueError,TypeError,ArithmeticError):return {'state':'unavailable','source':source}


