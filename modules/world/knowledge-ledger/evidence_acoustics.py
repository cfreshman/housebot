"""Read-only timing for cited acoustic evidence. No device or archive access.

The storage clock, the selected microphone window and a detector bin inside
that window have different meanings. Preserve the original receipt.
"""
from datetime import datetime,timezone
import math

_EPOCH=datetime(1970,1,1,tzinfo=timezone.utc)

def _us(text):
    dt=datetime.fromisoformat(text.replace('Z','+00:00'))
    if dt.tzinfo is None:raise ValueError('timezone required')
    d=dt-_EPOCH
    return (86400*d.days+d.seconds)*1_000_000+d.microseconds

def _count(n):
    return type(n) is int and n>0

def _numeric(n):
    return type(n) in (int,float) and math.isfinite(n)

def _duration_matches(start,end,count,rate):
    # Each ISO endpoint was rounded to a microsecond. The difference can
    # accumulate up to a microsecond of quantization, independently of rate.
    return abs((end-start)*rate-count*1_000_000)<=rate

def inspect(row,meta):
    if meta.get('kind') not in ('audio','sound-change') or meta.get('schema')!=1:return None
    keys=set(row.keys())
    if not {'source_kind','id','observed_at'}<=keys or row['source_kind']!='sensory-artifact':return None
    if row['id']not in (meta.get('evidenceIds')or[]):return None
    if 'source_id'in keys and row['source_id']!=meta.get('artifactId'):return None
    src=meta.get('source')
    if not src or meta.get('sources')!=[src]:return None
    try:
        window=meta['interval']
        start,end=(_us(window[k])for k in ('startAt','endAt'))
        if start>=end or _us(meta['observedAt'])!=end or round(row['observed_at']*1_000_000)!=end:return None
        has_marker=meta['kind']=='sound-change'
        data=meta['acousticChange']if has_marker else meta
        rate,n=data['sampleRate'],data['sampleCount']
        if not _count(rate) or not _count(n) or not _duration_matches(start,end,n,rate):return None
        info=dict(source=src,sampleRate=rate,sampleCount=n,startAt=window['startAt'],endAt=window['endAt'])
        if has_marker:
            nominal=_us(data['observedAt'])
            i=data['sampleIndex']
            if type(i)is not int or i<0 or i>=n or not start<=nominal<end:return None
            if not _duration_matches(start,nominal,i,rate):return None
            marker=dict(at=data['observedAt'],sampleIndex=i,kind=data['kind'],algorithm=data['algorithm'])
            for field in ('analysisWindowMs','stepMs','levelDifferenceDb','maxCallbackResidualMs'):
                if _numeric(data.get(field)):marker[field]=data[field]
            marker['basis']='Nominal detector position within the sample. Physical onset, emitter and cross-device alignment are unknown.'
            info['marker']=marker
        return info
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return None
