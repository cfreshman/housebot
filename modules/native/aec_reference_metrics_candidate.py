"""Numerical reference-coherent residual monitor candidate.
Estimates reference-projected room energy, not true ERLE. No PCM persistence/export.
Use on already aligned mic/reference arrays; caller can schedule off capture thread.
"""
import numpy as np
from scipy.signal import stft

def coherent_projection(raw,clean,refs,rate=16000,nfft=2048):
    raw=np.asarray(raw,dtype=float);clean=np.asarray(clean,dtype=float);refs=np.asarray(refs,dtype=float)
    if refs.ndim==1:refs=refs[:,None]
    if len(raw)!=len(clean) or refs.shape[0]!=len(raw) or len(raw)<nfft*12:return {'status':'insufficient'}
    if not all(np.all(np.isfinite(x)) for x in (raw,clean,refs)):return {'status':'invalid'}
    X=np.stack([stft(refs[:,i],fs=rate,window='hann',nperseg=nfft,noverlap=nfft//2,boundary=None,padded=False)[2]for i in range(refs.shape[1])],axis=-1) # freq,time,channels
    f=np.fft.rfftfreq(nfft,1/rate);band=(f>=300)&(f<=4000);X=X[band];Sxx=np.einsum('ftc,ftd->fcd',X.conj(),X)/X.shape[1];power=np.real(np.trace(Sxx,axis1=1,axis2=2));reg=np.maximum(power*1e-5,1e-12);Sxx+=reg[:,None,None]*np.eye(refs.shape[1])[None,:,:]
    def proj(y):
      Y=stft(y,fs=rate,window='hann',nperseg=nfft,noverlap=nfft//2,boundary=None,padded=False)[2][band];Sxy=np.einsum('ftc,ft->fc',X.conj(),Y)/X.shape[1];syy=np.mean(abs(Y)**2,axis=1)
      q=np.linalg.solve(Sxx,Sxy[...,None])[...,0];p=np.clip(np.real(np.sum(Sxy.conj()*q,axis=1)),0,syy);return p,syy
    raw_p,raw_total=proj(raw);clean_p,clean_total=proj(clean);pr,tr=float(np.sum(raw_p)),float(np.sum(raw_total));pc,tc=float(np.sum(clean_p)),float(np.sum(clean_total))
    if pr<1e-8 or tr<1e-8:return {'status':'no-measurable-reference-energy'}
    bands=[]
    for lo,hi in ((300,1000),(1000,2200),(2200,4001)):
      m=(f[band]>=lo)&(f[band]<hi);br,bc=float(np.sum(raw_p[m])),float(np.sum(clean_p[m]));bt=float(np.sum(raw_total[m]));bands.append({"hz":[lo,hi-1],"rawProjectionFraction":round(br/max(bt,1e-12),4),"referenceProjectedReductionDb":round(float(10*np.log10(max(br,1e-12)/max(bc,1e-12))),2) if br>1e-8 else None})
    return {'status':'estimated','referenceBands':bands,'referenceProjectedReductionDb':round(float(10*np.log10(max(pr,1e-12)/max(pc,1e-12))),2),'rawProjectionFraction':round(pr/tr,4),'cleanProjectionFraction':round(pc/max(tc,1e-12),4),'totalBandReductionDb':round(float(10*np.log10(tr/max(tc,1e-12))),2),'referenceCount':refs.shape[1],'basis':'multiple spectral coherence, regularized for correlated references; not independently attributable or true ERLE'}
if __name__=='__main__':
 rng=np.random.default_rng(95);x=rng.normal(size=64000);q=np.roll(x,100);near=rng.normal(size=len(x))*.7;raw=q+near;clean=q*.1+near;ref=np.column_stack([x,x*.7,x*1.3]);v=coherent_projection(raw,clean,ref);print(v);assert v['referenceProjectedReductionDb']>7 and v['totalBandReductionDb']<5
