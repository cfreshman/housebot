"""Bounded in-process room mic lane for accepted intercom only.
Wire offer() immediately after existing PortAudio raw frame conversion; do not
read the archive or route existing fully-cleaned Jarvis PCM into call-only mode.
No capture/network initiation. The authority and sink are supplied by owner
local accepted-call controller; neither a guest request nor a client flag opens it.
"""
from dataclasses import dataclass
from threading import Thread, Event
from queue import Queue,Full,Empty
from time import monotonic
import numpy as np
from selective_intercom_aec_candidate import SelectiveIntercomAEC,Call,FRAME

@dataclass(frozen=True)
class Admission:
    session_id:str
    epoch:int
    mic_id:str
    mic_generation:int
    mode:str="call-only"
    denoise:bool=False

class IntercomHostLane:
    def __init__(self,current_admission,aligned_refs,publish,*,aec_factory=SelectiveIntercomAEC,clock=monotonic):
        self.current=current_admission;self.aligned_refs=aligned_refs;self.publish=publish
        self.aec_factory=aec_factory;self.clock=clock
        self.q=Queue(maxsize=2);self.stop=Event();self.dropped=0;self.processed=0
        self.worker=Thread(target=self._run,daemon=True,name="accepted-intercom-mic")
        self.worker.start()
    def offer(self,raw,frame_start,frame_end_ms,adc_end_ms,mic_id,mic_generation):
        a=self.current()
        if not isinstance(a,Admission) or (a.mic_id,a.mic_generation)!=(mic_id,mic_generation) or self.stop.is_set():return False
        x=np.asarray(raw,dtype=np.int16)
        if x.shape!=(FRAME,):return False
        item=(a,x.copy(),frame_start,frame_end_ms,adc_end_ms,self.clock())
        try:self.q.put_nowait(item);return True
        except Full:self.dropped+=1;return False
    def _run(self):
        proc=None;bound=None;last=None
        try:
            while not self.stop.is_set():
                try:a,x,start,end,adc,enqueued=self.q.get(timeout=.08)
                except Empty:
                    if proc and self.current()!=bound:proc.close();proc=None;bound=None;last=None
                    continue
                if self.current()!=a or self.clock()-enqueued>.24:
                    self.dropped+=1;continue
                if bound!=a or last is not None and start!=last+FRAME:
                    if proc:proc.close()
                    proc=self.aec_factory();bound=a
                last=start
                try:
                    destinations,refs=self.aligned_refs(a,start,end,adc,x)
                    c=Call(a.session_id,a.mic_id,True,True,"host")
                    y,quality=proc.process(x,c,a.mode,destinations,refs,a.mic_generation,start,denoise=a.denoise)
                    # Recheck immediately before owner-local sink. Sink independently
                    # checks exact session/epoch to enforce time-of-use admission.
                    if y is not None and self.current()==a and not self.stop.is_set():
                        self.publish(a,y.tobytes(),{"frameStart":start,"frameEndMs":end,"adcEndMs":adc,"sampleRate":16000,"channels":1,**quality})
                        self.processed+=1
                except Exception:
                    self.dropped+=1
                    if proc:proc.close();proc=None;bound=None;last=None
        finally:
            if proc:proc.close()
    def close(self):
        self.stop.set();self.worker.join(timeout=.5)

