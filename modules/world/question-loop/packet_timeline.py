"""Historical camera timing on a common receiver, without approximating exposure."""
from collections import Counter,defaultdict
from statistics import median
from sample_lineage import us
import time

BASIS=('A same-source, unique matching video PTS in the local transport interval. The header '
       'and the archived datagram identify the first received video packet. This comparison '
       'does not decode or verify pixels. Packet receipt and decoded arrival are alternative '
       'receiver measurements, neither an exposure time nor proof of a common event.')

def _collect(state,src,rows):
    from camera_replay import _target,directory,_streams,MAX_SECONDS
    from sensor_archive import WEEK
    from native_steps import _clock,native_packet_times
    root=directory(state,src)
    if not root:return
    jobs=[]
    for view in rows:
        if view.get('source')!=src or view.get('annotated') or view.get('derivation'):continue
        target=_target(view)
        if not target:continue
        pts,sha,_,cc=target
        mono=cc.get('decodedArrivalMonotonicNs')
        if type(mono)is not int or mono<=0:continue
        tm=us(view['observedAt'])
        if not time.time()-WEEK<=tm/1.e6<=time.time():continue
        jobs.append((tm,pts%(1<<33),mono,sha))
    if not jobs:return
    jobs=sorted(set(jobs));i=0
    while i<len(jobs):
        first=i
        while i<len(jobs)and jobs[i][0]-jobs[first][0]<=MAX_SECONDS*1.e6:i+=1
        group=jobs[first:i];wanted={z[1]for z in group}
        # Look one existing media window before the selected arrivals and allow
        # receipt by a separate local fanout subscriber just after the decoder.
        earliest=max(time.time()-WEEK,group[0][0]/1.e6-MAX_SECONDS);last=group[-1][0]/1.e6+1.
        observations=defaultdict(list)
        for epoch,data,index in _streams(root,src,earliest,last,locations=True):
            for pts,position in native_packet_times(data,0,1<<33):
                k=pts%(1<<33)
                if k not in wanted:continue
                stamp=_clock(data,index,position,pts)
                if stamp is not None:observations[k].append(dict(stamp,archiveEpoch=epoch))
        if root!=directory(state,src):return
        for tm,pt,mono,sha in group:
            options=observations[pt]
            if len(options)!=1:continue
            v=options[0];receive=int(v['packetUtcNs']);packetMono=int(v['packetMonotonicNs'])
            if receive/1.e9<time.time()-WEEK or receive/1.e9>time.time():continue
            yield (tm,sha),dict(v,sourcePts90k=pt,decodedMinusPacketMs=(tm*1000-receive)/1e6,
                monotonicDifferenceMs=(mono-packetMono)/1e6)

def add(state,src,images,trace,sound):
    """Preserve every original decoded position. Never move an index into a missing interval."""
    try:
        import av
        clocks=dict(_collect(state,src,[x['payload']['view'] for x in images]))
    except (OSError,ValueError,ImportError,KeyError,ArithmeticError,TypeError):
        return
    if not clocks:return
    counts=Counter();gaps=[];shifts=[]
    tick=sound.boundary_ns(1)-sound.origin_ns
    for f in trace['frames']:
        key=(us(f['observedAt']),f['parentSha256'])
        if key not in clocks:continue
        row=dict(clocks[key]);gaps.append(row['decodedMinusPacketMs'])
        delta=int(row['packetUtcNs'])-sound.origin_ns
        place=delta//tick
        if place<0:relation='before'
        elif place>=sound.count:relation='after'
        else:relation='inside'
        counts[relation]+=1
        row.update(againstSelectedAudio=relation,nominalMicIndexAtPacket=place if relation=='inside'else None)
        if relation=='inside' and f.get('nominalMicIndex')is not None:
            shifts.append(f['nominalMicIndex']-place)
        f['firstVideoPacket']=row
    if not gaps:return
    trace['packetTiming']=dict(basis=BASIS,matched=len(gaps),frames=len(trace['frames']),
        againstSelectedAudio=dict(counts),decodedMinusPacketMs=[round(f(gaps),4)for f in (min,median,max)],
        medianIndexDifference=median(shifts)if shifts else None)
