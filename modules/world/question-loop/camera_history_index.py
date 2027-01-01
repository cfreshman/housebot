"""Receiver times in the existing video index. Payloads remain unverified until replay."""
from contextlib import closing
import heapq,time,math,json
from sample_lineage import us
import sensor_archive as archive

def padding(start,end):
    # The disk index is fractional UTC seconds. ObservedAt is stored as ISO
    # microseconds. Include one timestamp tick plus floating point conversion
    # error for lookup only. Membership always uses the recorded timestamp.
    return .000001+2*max(math.ulp(start),math.ulp(end))

def samples(state,source,start,end,live):
    delta=padding(start,end)
    history=archive.archived(state,source,start-delta,end+delta,'video-frame')
    originals={m.get('packetIdentity') for _,m,_ in live if m.get('packetIdentity')}
    if originals:history=[row for row in history if row[1].get('packetIdentity') not in originals]
    result=[]
    for _,m,b in archive.merge(live,history):
        stamp=us(m['observedAt'])/1.e6
        if start<=stamp<=end:result.append((stamp,m,b))
    return sorted(result,key=lambda row:row[0])

def stamps(state,source,start,end,*,bin_seconds=None):
    root=archive.policy(state)
    if root is None:return
    origin=start
    now=time.time();start=max(start,now-archive.WEEK);end=min(end,now+.25)
    delta=padding(start,end);lo=start-delta;hi=end+delta
    if end<=start:return
    spool=archive.spool_policy(state)
    def partition_times(path):
        if not path.is_file():return
        # The ordinary source/media/time index covers this query. Do not read
        # images or calibration payloads just to locate candidate windows.
        with closing(archive.connect(path))as db:
            first=True
            for row in db.execute("SELECT t FROM sample WHERE source=? AND media='video-frame' AND t>=? AND t<? ORDER BY t",(source,lo,hi)):
                t=row[0]
                # The first usable row can become a resume cursor. Read
                # metadata there and only near endpoints or bin boundaries.
                boundary=first or t-start<=delta or end-t<=delta
                if not boundary and bin_seconds:
                    boundary=abs(math.remainder(t-origin,bin_seconds))<=delta
                if not boundary:
                    yield t
                    continue
                for (raw,) in db.execute("SELECT meta FROM sample WHERE source=? AND media='video-frame' AND t=?",(source,t)):
                    try:stamp=us(json.loads(raw)['observedAt'])/1.e6
                    except (KeyError,TypeError,ValueError,ArithmeticError):continue
                    if start<=stamp<end:
                        first=False
                        yield stamp
    last=None
    for h in archive.hour_range(lo,hi):
        sources=archive.partition_paths(root,source,h,spool[0]if spool else None)
        for t in heapq.merge(*(partition_times(p)for p in sources)):
            if t!=last:yield t,{}
            last=t
