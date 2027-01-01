"""Receipt-based latest edge for the existing live-only 2Hz snapshot broker.
No camera controls, archive changes, or physical-exposure claims. Independent
newer ingress evidence is required to reopen a decoder for persistent backlog.
"""
from fractions import Fraction
from sample_freshness import packet_delay_ms
import math

class LatestPreviewEdge:
    def __init__(self, sample_period_ms=500, clock_report_period_ms=1000):
        self.sample_period_ms=sample_period_ms
        self.report_period_ms=clock_report_period_ms
        self.lag_budget_ms=max(2*sample_period_ms,1600+sample_period_ms) # measured live decoder reopen floor 1.6s plus one snapshot period
        self.stale_run=0
        self.epoch=None

    def decide(self,source,stamp,clock,report):
        result={'action':'publish','packetDelayMs':None,'edgeLagMs':None,'incomingFresh':False,'lagBudgetMs':self.lag_budget_ms}
        if not isinstance(clock,dict) or not isinstance(report,dict):self.stale_run=0;return result
        if report.get('source')!=source or not clock.get('transportEpoch') or clock['transportEpoch']!=report.get('sourceEpoch'):
            self.stale_run=0;return result
        epoch=(clock.get('transportEpoch'),clock.get('decoderEpoch'))
        if epoch!=self.epoch:self.epoch=epoch;self.stale_run=0
        snapshot={'source':source,'observedAt':stamp,'captureClock':clock}
        delay=packet_delay_ms(snapshot,report);result['packetDelayMs']=delay
        p=clock.get('sourcePts');n=clock.get('sourceTimebaseNumerator');d=clock.get('sourceTimebaseDenominator');mono=clock.get('decodedArrivalMonotonicNs')
        records=report.get('videoPTS')
        if not all(type(v)is int for v in (p,n,d,mono)) or min(n,d,mono)<=0 or not isinstance(records,list) or not records:
            self.stale_run=0;return result
        ticks=Fraction(p*n*90000,d)
        if ticks.denominator!=1:self.stale_run=0;return result
        last=records[-1];prev=records[-2] if len(records)>1 else None
        if not isinstance(last,dict) or not isinstance(prev,dict) or not all(type(last.get(k))is int for k in ('pts90k','arrivalMonoNs','pid')) or not all(type(prev.get(k))is int for k in ('pts90k','arrivalMonoNs','pid')):
            self.stale_run=0;return result
        # RFC MPEG-TS PTS cycle: use signed 33-bit difference, never compare epochs.
        mod=1<<33;delta=lambda a,b:((a-b+mod//2)%mod)-mod//2
        edge=delta(last['pts90k'],ticks.numerator)/90.0
        # Only use a cross-record edge when CaptureEpoch actually established the
        # decoder's origin; an exact same-PTS packet join also proves the binding.
        if delay is not None or clock.get('transportEpochBasis') in ('same-source-published-pts','continuous-decoder'):
            result['edgeLagMs']=max(0,edge)
        # Published ingress clock is only 1Hz; allow one tick plus sample period
        # when deciding whether a new independent GOP should be available.
        last_age=(mono-last['arrivalMonoNs'])/1e6
        incoming=prev['pid']==last['pid'] and delta(last['pts90k'],prev['pts90k'])>0 and -self.sample_period_ms<=last_age<=self.report_period_ms+self.sample_period_ms
        result['incomingFresh']=incoming
        measured=[x for x in (delay,result['edgeLagMs']) if isinstance(x,(int,float)) and math.isfinite(x)]
        old=bool(measured) and max(measured)>self.lag_budget_ms
        if not old:self.stale_run=0;return result
        self.stale_run+=1;result['action']='drop'
        # A source-live stale decoded frame is not useful for latest preview. Two
        # consecutive overdue selected frames prove backlog instead of a transient.
        # Reopen the exact decoder, not the camera or fanout, to find the next IDR.
        # An entire extra clock-report period of lateness is already strong proof.
        severe=max(measured)>self.lag_budget_ms+self.report_period_ms
        if incoming and (self.stale_run>=2 or severe):result['action']='reopen'
        return result
