"""Read-only sample provenance for captured pcm-hop-v1 microphone receipts.

No media, device or provider access. All slices are half-open sample offsets.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_STEP_NS = 62500
_WINDOW = 15600

def us(value):
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    return (t - _EPOCH) // timedelta(microseconds=1)

@dataclass(frozen=True)
class Recording:
    origin_ns: int
    count: int
    wav_sha: str
    # (callback end, raw SHA-256, offset of raw sample 0 relative to delivered sample 0)
    anchors: tuple
    cadence_only: int
    observed_start: str
    observed_end: str
    source: str = 'pc-mic'

    def boundary_ns(self, sample):
        """Exact *nominal* callback-basis position. No ADC or exposure claim."""
        if type(sample) is not int or not 0 <= sample <= self.count:
            raise ValueError('outside selected recording')
        return self.origin_ns + sample * _STEP_NS

    def cut(self, when_us):
        # Index of the first sample at or after this receiver microsecond.
        return min(self.count,max(0,(when_us*1000-self.origin_ns+_STEP_NS-1)//_STEP_NS))

    def boundary_iso(self, sample):
        """Reuse original outer bounds. Round internal cuts once to nearest µs."""
        instant = self.boundary_ns(sample)
        if sample == 0:
            return self.observed_start
        if sample == self.count:
            return self.observed_end
        return (_EPOCH + timedelta(microseconds=(instant+500)//1000)).isoformat()

def recorded(coverage):
    """No inference from a requested time range or a later rolling-buffer read."""
    if not isinstance(coverage.get('source'),str) or not coverage['source'] or (coverage.get('stitchVersion'),coverage.get('sampleRate'),
        coverage.get('channels')) != ('pcm-hop-v1',16000,1):
        return None
    chosen = coverage['selectedRun']
    if type(chosen) is not int or not 0<=chosen<len(coverage['runs']):
        raise ValueError('invalid selected run')
    run = coverage['runs'][chosen]
    lo, hi = run['sampleSlice']
    if type(lo) is not int or type(hi) is not int:
        raise ValueError('invalid sample slice')
    points = tuple((us(w['callbackEndAt']), w['windowSha256'], w['runOffsetSamples']-lo)
                   for w in coverage['windows'] if w['run'] == chosen)
    if (not points or any(type(offset) is not int or not isinstance(key,str) or len(key)!=64 or
                          any(c not in '0123456789abcdef' for c in key) for _,key,offset in points) or points[0][2] != -lo or lo < 0 or
        hi-lo != run['sampleCount'] or hi-lo != coverage['sampleCount'] or hi<=lo or
        points[-1][2]+_WINDOW < hi-lo or
        any(b[0]<=a[0] or b[2]-a[2] not in (7680,15360) for a,b in zip(points,points[1:]))):
        raise ValueError('inconsistent sample lineage')
    origin=us(run['originAt'])*1000 + lo*_STEP_NS
    if any(abs(us(coverage[key])*1000-ns)>500 for key,ns in (
            ('actualStartAt',origin),('actualEndAt',origin+(hi-lo)*_STEP_NS))):
        raise ValueError('callback and sample bounds disagree')
    return Recording(origin, hi-lo, coverage['sha256'],
                     points,run['cadenceOnlyJoins'],coverage['actualStartAt'],coverage['actualEndAt'],coverage['source'])

def common_samples(left,right):
    """Exact source intersections witnessed by identical original windows.

    No matching window means insufficient evidence, not proof of disjoint audio.
    """
    if left is None or right is None or left.source!=right.source:
        return None
    right_offsets = {(t,sha):off for t,sha,off in right.anchors}
    witnesses = []
    for t,sha,i in left.anchors:
        j = right_offsets.get((t,sha))
        if j is None:
            continue
        shift = j-i
        lo = max(0,-shift,i)
        hi = min(left.count,right.count-shift,i+_WINDOW)
        if hi > lo:
            witnesses.append((shift,lo,hi))
    if not witnesses:
        return None
    shifts = {w[0] for w in witnesses}
    if len(shifts) != 1:
        raise ValueError('conflicting sample lineage')
    delta = next(iter(shifts))
    spans = []
    for _,lo,hi in sorted(witnesses):
        if spans and spans[-1][1] >= lo:
            spans[-1][1] = max(spans[-1][1],hi)
        else:
            spans.append([lo,hi])
    return dict(sharedWindows=len(witnesses),
                leftRanges=spans,rightRanges=[[a+delta,b+delta] for a,b in spans],
                sharedSamples=sum(b-a for a,b in spans),
                nominalOriginResidualNs=right.origin_ns+delta*_STEP_NS-left.origin_ns,
                cadenceOnlyJoins=left.cadence_only+right.cadence_only)
