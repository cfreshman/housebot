"""Look for independent observations inside the largest sampled-camera gap."""
from collections import Counter
from pathlib import Path
import json,time
import numpy as np
from history_sensor import seconds,when
import camera_replay as video
from video_clocks import GAP
from sensor_archive import WEEK
FORMAT=np.dtype([('utc','<u8'),('monotonic','<u8'),('offset','<u8'),('size','<u4')])
assert FORMAT.itemsize==video._ENTRY.size

def window(state,src,left,right):
    folder=video.directory(state,src)
    if not folder:return dict(status='not-configured')
    low=max(round(left*1e6)*1000,int((time.time()-WEEK)*1.e9))
    high=round(right*1e6)*1000
    if high<=low:return dict(status='outside-retention')
    records=0;volume=0;files=0;errors=0;first=None;last=None;modes=Counter()
    for minute,p,epoch in video.minutes(folder,low/1e9,high/1e9):
        try:
            doc=json.loads(p.read_bytes())
            if (doc['schema'],doc['source'],doc['minute'],doc['transportEpoch'])!=(1,src,minute,epoch):raise ValueError('mismatched archive metadata')
            idx=p.with_suffix('.idx');media=p.with_suffix('.ts')
            if idx.resolve().parent!=folder or media.resolve().parent!=folder:raise ValueError('ambiguous stream')
            n=doc['datagrams'];size=doc['bytes']
            if not n>0 or idx.stat().st_size<n*FORMAT.itemsize or media.stat().st_size<size:raise ValueError('short segment')
            files+=1
            # A complete clock minute is entirely included by construction of the
            # UTC-minute partition. Partial minutes use actual index entries only.
            if low<=minute*60_000_000_000 and high>=(minute+1)*60_000_000_000:
                count=n;volume+=size
            else:
                data=np.fromfile(idx,dtype=FORMAT,count=n)
                if len(data)!=n:raise ValueError('short index')
                keep=data[(data['utc']>=low)&(data['utc']<high)]
                if not len(keep):continue
                if (np.any(keep['offset']>=size)or np.any(keep['size']>size-keep['offset'])):raise ValueError('outside segment')
                count=len(keep);volume+=int(np.sum(keep['size']))
            records+=count;modes[doc.get('archiveCaptureMode','unknown')]+=count
        except (ValueError,OSError,KeyError,TypeError,OverflowError):errors+=1
    return dict(status='partial-index'if errors else 'indexed'if records else'no-indexed-packets',
             indexSegments=files,unreadableSegments=errors,receivedDatagrams=records,indexedBytes=volume,
             receivingModes=dict(modes))

def describe(state,src,info,poseTimes,begin,end,known):
    report=info.get('archive')
    if not report or report['largestGapSeconds']<=float(GAP):return None
    a,b=map(seconds,report['largestGap'])
    # A gap begins after its last observed frame. If the gap starts at the
    # query boundary without such a frame, keep that boundary in the search.
    if report.get('first')and seconds(report['first'])<=a:a+=.000001
    a=max(begin,a);b=min(end,known,b)
    if a>=b:return None
    stamps=[t for t,_ in poseTimes if a<=t<b]
    support=window(state,src,a,b)
    data=dict(startAt=when(a),endExclusive=when(b),poseRecords=len(stamps),transport=support,
        basis='Inside the largest sampled-image gap. Packet indexes and pose records are separate evidence of reception, not proof that a picture can be reproduced. A missing record does not prove that the camera was off.')
    if stamps:
        data.update(firstPoseAt=when(stamps[0]),lastPoseAt=when(stamps[-1]))
    if stamps and support.get('receivedDatagrams'):
        data['inspectSamples']=dict(kind='samples',sources=[src],timeRange=dict(startAt=when(a),endAt=when(b)))
    return data
