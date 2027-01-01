"""Candidate shared pink residual echo projection. No new capture, recognizer,
output route, or PCM storage. The input is already verified shared AEC output.
Uses exact per-source filter lead + causal history; cross-validated prediction
rather than gating speech on VAD or interpreting decoded text.
"""
import numpy as np
class ResidualReferenceProjector:
    def __init__(self,rate=16000,frame=1280,tail_ms=150):
        self.rate=rate;self.frame=frame;self.tail=int(rate*tail_ms/1000);self.early=int(rate*.02)
        self.history={};self.model=None
    def reset(self):self.history.clear();self.model=None
    def _reference(self,row,lag):
        z,base,_,_=row;a=base-lag
        if a<0 or a+self.frame>len(z):return None
        f=z[a:a+self.frame].copy();f-=f.mean();return f
    def _feature(self,row,lag,kind):
        f=self._reference(row,lag)
        if f is None:return None
        if kind=='cubic':
            p=float(np.dot(f,f))/len(f)
            if p<=1:return None
            q=f*f*f/max(1,p);q-=q.mean();q-=f*float(np.dot(f,q))/max(1,float(np.dot(f,f)))
            f=q
        return f
    def _matrix(self,available,features):
        cols=[]
        for k,lag,kind in features:
            if k not in available:return None
            f=self._feature(available[k],lag,kind)
            if f is None or float(np.dot(f,f))<1:return None
            cols.append(f)
        return np.column_stack(cols)if cols else None
    def _lag_candidates(self,x,row):
        z,base,_,_=row;lo=max(0,base-self.tail);hi=min(len(z)-self.frame,base+self.early)
        if hi<lo:return []
        seg=z[lo:hi+self.frame];p=float(np.dot(x,x))
        if p<1:return []
        dots=np.correlate(seg,x,mode='valid')
        cs=np.r_[0.,np.cumsum(seg)];cs2=np.r_[0.,np.cumsum(seg*seg)]
        ns=cs[self.frame:]-cs[:-self.frame];n2=cs2[self.frame:]-cs2[:-self.frame]-ns*ns/self.frame
        scores=np.zeros(len(dots));v=n2>1;scores[v]=np.abs(dots[v])/np.sqrt(p*n2[v])
        result=[]
        for _ in range(2):
            i=int(np.argmax(scores));score=float(scores[i])
            if score<.24:break
            result.append((base-(lo+i),score));scores[max(0,i-32):i+33]=0
        return result
    @staticmethod
    def _fit(A,x):
        scale=np.sqrt(np.mean(A*A,axis=0));scale=np.maximum(scale,1e-8);B=A/scale
        g=B.T@B;ridge=max(1e-6,float(np.trace(g))/max(1,len(scale))*1e-3)
        return np.linalg.solve(g+ridge*np.eye(len(scale)),B.T@x)/scale
    @staticmethod
    def _validation(x,p):
        a=float(np.dot(x,x));b=float(np.dot(p,p));cross=float(np.dot(x,p))
        if a<=1 or b<=1:return None
        beta=cross/b
        if not .35<=beta<=2.5:return None
        out=x-p*min(1.,beta);ratio=float(np.dot(out,out))/a
        return (out,ratio) if ratio<.985 else None
    def process(self,pink,refs,sources,at):
        original=np.asarray(pink,dtype=np.int16)
        if original.shape!=(self.frame,):raise ValueError('exact pink frame')
        x=original.astype(np.float64);mean=x.mean();x-=mean
        new={};available={}
        for k,ref in refs.items():
            s=sources.get(k,{})
            lead=s.get('leadSamples');sig=(s.get('referenceGeneration'),s.get('offset'),lead)
            if not s.get('referenceVerified') or s.get('mode') not in ('aligned','silent-reference') or not isinstance(lead,int) or not 0<=lead<=self.rate:continue
            f=np.asarray(ref,dtype=np.float64)
            if f.shape!=(self.frame,):continue
            old=self.history.get(k);cont=old is not None and old[0]==sig and abs(at-old[1]-1000*self.frame/self.rate)<35
            z=np.concatenate((old[2] if cont else np.empty(0),f));z=z[-(lead+self.tail+2*self.frame):].copy()
            new[k]=(sig,at,z);base=len(z)-lead-self.frame
            if cont and base>=0 and s.get('mode')=='aligned':available[k]=(z,base,sig,at)
        self.history=new
        key=tuple((k,available[k][2])for k in sorted(available))
        if not available or float(np.dot(x,x))<1:
            self.model=None;return original,{'applied':False,'reason':'no-coherent-reference'}
        best=None;trained=False
        # A previously validated exact-generation predictor survives independent
        # near-end speech; only subtract if actual current prediction improves
        # the frame with credible same-sign residual projection.
        if self.model and self.model[0]==key:
            _,features,c=self.model;A=self._matrix(available,features)
            if A is not None:best=self._validation(x,A@c)
        else:self.model=None
        features=[];scores=[]
        for k,row in available.items():
            for lag,corr in self._lag_candidates(x,row):
                features.append((k,lag,'linear'));scores.append(corr)
                q=self._feature(row,lag,'cubic')
                if q is not None and float(np.dot(q,q))>1:features.append((k,lag,'cubic'))
        A=self._matrix(available,features)
        if A is not None and max(scores,default=0)>=.38:
            # Learn in one half; validate on the other, then reverse. This
            # excludes a fitted coincidence with independent near speech.
            mid=len(x)//2
            try:
                a=self._fit(A[:mid],x[:mid]);b=self._fit(A[mid:],x[mid:])
                left=self._validation(x[:mid],A[:mid]@b);right=self._validation(x[mid:],A[mid:]@a)
                if left and right and left[1]<.90 and right[1]<.90:
                    cross=np.concatenate((left[0],right[0]));ratio=float(np.dot(cross,cross))/max(1,float(np.dot(x,x)))
                    if ratio<.78:
                        c=self._fit(A,x);self.model=(key,features,c);trained=True
                        if best is None or ratio<best[1]:best=(cross,ratio)
            except np.linalg.LinAlgError:pass
        if best is None:return original,{'applied':False,'reason':'not-validated','trained':trained}
        out=np.clip(np.rint(best[0]+mean),-32768,32767).astype(np.int16)
        return out,{'applied':True,'trained':trained,'residualReductionDb':round(-10*np.log10(max(1e-9,best[1])),3),'referenceCount':len(available)}
