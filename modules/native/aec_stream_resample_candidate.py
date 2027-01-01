"""Causal rational playback resampling, one input block at a time.
Retains exact sample-count ratio and short FIR history; no 80ms lookahead.
"""
import math
import numpy as np
from scipy import signal

class CausalPCM16:
    def __init__(self,in_rate,out_rate=16000):
        g=math.gcd(in_rate,out_rate);self.up=out_rate//g;self.down=in_rate//g
        if self.up==self.down==1:self.h=None;self.history=np.zeros(0);return
        m=max(self.up,self.down);self.h=signal.firwin(20*m+1,1/m,window=("kaiser",5.0))*self.up
        # History count integral in rational phase, long enough for FIR's
        # finite support. No reset across normal blocks.
        count=math.ceil((len(self.h)-1)/self.up/self.down)*self.down
        self.history=np.zeros(count)
    def process(self,x):
        x=np.asarray(x,dtype=np.float32)
        if len(x)*self.up%self.down:raise ValueError("input block does not have integral output length")
        count=len(x)*self.up//self.down
        if self.h is None:y=x
        else:
            padded=np.concatenate((self.history,x))
            y=signal.upfirdn(self.h,padded,self.up,self.down)
            skip=len(self.history)*self.up//self.down
            y=y[skip:skip+count]
            self.history=padded[-len(self.history):].copy()
        if len(y)!=count:raise ValueError("resampler output length")
        return np.rint(np.clip(y,-1,32767/32768)*32768).astype("<i2")
