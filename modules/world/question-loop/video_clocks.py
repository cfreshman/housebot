"""Receiver UTC, source presentation time and local model playback are distinct clocks."""
from bisect import bisect_left
from datetime import datetime, timedelta, timezone
from fractions import Fraction

# Existing broker marks an unsampled interval longer than 1.5 s as a gap.
GAP=Fraction(3,2)
# Installed LFM3's sampling clock. A nominal rate inferred from receiver jitter
# can cause a second temporal downsample even when all samples were supplied.
LFM_PLAYBACK_FPS=2.0


def _utc(s):
    x=datetime.fromisoformat(s.replace('Z','+00:00'))
    if x.tzinfo is None:raise ValueError('UTC offset required')
    return x.astimezone(timezone.utc)


def _source(view):
    c=view.get('captureClock') or view.get('clock') or {}
    values=(c.get('sourcePts'),c.get('sourceTimebaseNumerator'),c.get('sourceTimebaseDenominator'))
    if any(type(v) is not int for v in values) or min(values[1:])<=0:return None
    pts,n,d=values
    clock=(view.get('source'),view.get('lensEpoch'),c.get('transportEpoch'),c.get('decoderEpoch'),n,d)
    if not all(clock):return None
    return clock,Fraction(pts*n,d)


def break_in_stream(a,b):
    x,y=_source(a),_source(b)
    if x is None or y is None:return False
    return x[0]!=y[0] or not 0<y[1]-x[1]<=GAP


def times(views):
    arrival=[_utc(v['observedAt']) for v in views]
    receiver=[(t-arrival[0]).total_seconds() for t in arrival]
    sources=[_source(v) for v in views]
    continuous=(all(sources)
        and all(x[0]==y[0] and 0<y[1]-x[1]<=GAP for x,y in zip(sources,sources[1:]))
        and all(0<b-a<=GAP for a,b in zip(receiver,receiver[1:])))
    result={'receiverOffsetsSeconds':receiver,'sourceOffsetsSeconds':None}
    if continuous:
        result['sourceOffsetsSeconds']=[float(t-sources[0][1]) for _,t in sources]
    return result


def decision_timeline(views):
    clocks=times(views)
    source=clocks['sourceOffsetsSeconds']
    wire=source if source is not None else clocks['receiverOffsetsSeconds']
    axis='source-pts' if source is not None else 'receiver-arrival'
    if not wire or any(r<=l for l,r in zip(wire,wire[1:])):raise ValueError('video timestamps')
    return dict(**clocks,firstObservedAt=views[0]['observedAt'],lastObservedAt=views[-1]['observedAt'],
                frameTimesSeconds=wire,durationSeconds=wire[-1],modelTimeBasis=axis,
                timeBasis='Relative '+axis+' of sampled frames. Exposure, unseen intervals and synchronization are unknown.')


def receiver_bounds(timeline, offsets):
    """Back-project each estimate through its real pair of arrival anchors.

    Interpolation is only used for the source-relative axis within the original
    continuous epoch. Also return the enclosing observations. Neither estimates
    the physical exposure or invents an observation inside the interval.
    """
    if timeline.get('modelTimeBasis')!='source-pts':
        origin=_utc(timeline['firstObservedAt'])
        return {'estimatedReceiverRange':[(origin+timedelta(seconds=t)).isoformat() for t in offsets],
                'receiverEstimateBasis':'Relative to the first observed arrival. Sample gaps remain unknown.'}
    provider=timeline['frameTimesSeconds']
    observed=timeline['receiverOffsetsSeconds']
    origin=_utc(timeline['firstObservedAt'])
    ranges=[];times=[];clamped=False
    for value in offsets:
        t=min(max(value,provider[0]),provider[-1])
        clamped|=t!=value
        r=bisect_left(provider,t)
        l=r if t==provider[r] else r-1
        ranges.append([l,r])
        at=observed[l]
        if l!=r:
            at+=(observed[r]-observed[l])*(t-provider[l])/(provider[r]-provider[l])
        times.append((origin+timedelta(seconds=at)).isoformat())
    return {'estimatedReceiverRange':times,'receiverAnchorIndexPairs':ranges,
            'clampedToPresentedSpan':clamped,
            'receiverEstimateBasis':'Piecewise linear between recorded source PTS and receiver arrivals. Zero-based anchors bound each estimate. Physical timing remains uncertain.'}


def delivery_steps(views):
    """Compare elapsed clocks only between original neighbors within one stream."""
    def monotonic(v):
        c=v.get('captureClock') or v.get('clock') or {}
        value=c.get('decodedArrivalMonotonicNs')
        if type(value) is not int or value<0 or not c.get('decodedArrivalAt'):return None
        if _utc(c['decodedArrivalAt'])!=_utc(v['observedAt']):return None
        return value
    for i,(left,right) in enumerate(zip(views,views[1:])):
        d=_utc(right['observedAt'])-_utc(left['observedAt'])
        elapsed=(d.days*86400+d.seconds)*1000000+d.microseconds
        a,b=_source(left),_source(right)
        row=dict(frames=[i,i+1],arrivalMs=elapsed/1000)
        if not a or not b:row['status']='no-shared-clock'
        elif a[0]!=b[0]:row['status']='different-epoch'
        elif b[1]<=a[1]:row['status']='nonincreasing-presentation'
        else:
            pts=b[1]-a[1]
            row.update(status='compared',presentationMs=round(float(1000*pts),6),
                       arrivalMinusPresentationMs=round(float(Fraction(elapsed,1000)-1000*pts),6))
            u,v=monotonic(left),monotonic(right)
            if u is not None and v is not None and v>u:
                row.update(decoderElapsedMs=(v-u)/1e6,
                           utcMinusDecoderMs=(elapsed*1000-(v-u))/1e6,
                           decoderMinusPresentationMs=round(float(Fraction(v-u,1000000)-1000*pts),6))
        yield row

def delivery(views):
    """Summarize the actual sequence. No guessed exposure or retimed original."""
    from collections import Counter
    steps=list(delivery_steps(views));counts=Counter(row['status']for row in steps)
    out=dict(samples=len(views),compared=counts.pop('compared',0),
             unavailable=dict(counts),
             basis='Zero-based neighboring frames. Arrival is receiver UTC. Presentation is relative camera time. Decoder elapsed is monotonic where recorded. No measurement of actual exposure, absolute delay or clock synchronization.')
    checked=[r for r in steps if r['status']=='compared']
    with_mono=[r for r in checked if 'decoderElapsedMs'in r]
    if checked:
        out['largestDisagreement']=max(checked,key=lambda r:abs(r['arrivalMinusPresentationMs']))
        out['longReceiverSteps']=sum(r['arrivalMs']>float(GAP*1000)for r in checked)
        out['longPresentationSteps']=sum(r['presentationMs']>float(GAP*1000)for r in checked)
    if with_mono:
        out['monotonicComparisons']=len(with_mono)
        out['maxAbsUtcMinusDecoderMs']=max(abs(r['utcMinusDecoderMs'])for r in with_mono)
    return out
