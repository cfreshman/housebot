"""Metadata-only split policy for already oversized clip windows."""
from collections import defaultdict


def cameras(timeline, w):
    streams = defaultdict(list)
    for i in w.indexes:
        streams[timeline.views[i]['source']].append(i)
    return streams


def reciprocal_neighbors(timeline, w):
    """Unique mutual nearest neighbors by receiver time. No synchronization claim."""
    sources = cameras(timeline, w)
    times = timeline.times

    def nearest(i, other):
        d = min(abs(times[j] - times[i]) for j in other)
        hits = [j for j in other if abs(times[j] - times[i]) == d]
        return hits[0] if len(hits) == 1 else None

    edges = []
    for k, a in enumerate(sources.values()):
        for b in list(sources.values())[k+1:]:
            for i in a:
                j = nearest(i, b)
                if j is not None and nearest(j, a) == i:
                    edges.append(tuple(sorted((i, j))))
    return edges


def split_overflow(timeline, w):
    """Replace split(w) at existing overflow branches only. Never call a provider."""
    streams = cameras(timeline, w)
    if len(streams) < 2:
        return timeline.split(w)
    ii, times = w.indexes, timeline.times
    cuts = [p for p in range(1,len(ii)) if times[ii[p-1]] < times[ii[p]]]
    if not cuts:
        return timeline.split(w)
    edges = reciprocal_neighbors(timeline, w)

    def cost(p):
        left = set(ii[:p])
        incomplete = sum(not left.intersection(ids) or left.issuperset(ids)
                         for ids in streams.values())
        broken = sum((a in left) != (b in left) for a,b in edges)
        return incomplete, broken, abs(len(ii)-2*p), -(times[ii[p]]-times[ii[p-1]])

    p = min(cuts, key=cost)
    cut = (times[ii[p-1]] + times[ii[p]] + 1) // 2
    return w._replace(hi=cut, indexes=ii[:p]), w._replace(lo=cut, indexes=ii[p:])


def initial_windows(timeline, grouping):
    """Scope the original selection. Never infer task type from focus text."""
    w=timeline.root
    if grouping=='joint':
        return [w]
    if grouping!='by-source':
        raise ValueError('unsupported media grouping')
    result=[w._replace(indexes=tuple(ii),use_audio=False,single_source=True)
            for ii in cameras(timeline,w).values()]
    if timeline.n:
        result.append(w._replace(indexes=(),use_audio=True,single_source=True))
    return result


def inputs(timeline, w):
    sources=list(cameras(timeline,w))
    audio=bool(w.use_audio and timeline.n and timeline.sample(w.hi)>timeline.sample(w.lo))
    return {'cameraSources':sources,'viewIndexes':list(w.indexes),
            'microphoneSource':timeline.ac['source'] if audio else None}


def label(scope):
    labels=['video '+s for s in scope['cameraSources']]
    if scope['microphoneSource']:
        labels.append('audio '+scope['microphoneSource'])
    return ', '.join(labels)
