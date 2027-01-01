"""Recompute appearance evidence on already captured archive selections, without extending the rolling index."""
import time,json
from collections import Counter
import sensor_archive as sa
from visual_events import VisualEvents
from visual_stream import stamp
from history_sensor import seconds,when
import local_clip_broker as ring
import sensory_workspace as sw
def replay(state,name,start,end,allowed,*,pad=25):
    sw._scope([name],allowed)
    bank=VisualEvents();seen=set();records=[];instants=[];frames=0
    left=max(start-pad,time.time()-sa.retention(state,ring.RETENTION))
    while left<end:
        right=min(end,left+10)
        for t,m,raw in ring.samples(state,name,left,right,'video-frame'):
            if m.get('source')!=name or m.get('mediaType')!='video-frame' or not left<=t<right:continue
            if abs(stamp(m['observedAt'])-t)>1e-6:continue
            if (t,m['sha256'])in seen:continue
            seen.add((t,m['sha256']))
            frames+=1
            if t>=start:instants.append(t)
            for v in bank.push(m,raw):
                if start<=stamp(v['laterCheckedAt'])<end:records.append(v)
        left=right
    return records,instants,dict(checkedFrames=frames,sourceFrames=len(instants),clockBreaks=bank.counts.get('reset',0),warmupSeconds=pad)

def snapshot(state,names,left,right,allowed):
    """A query-local index only. No archived bytes, graph records or source clocks are modified."""
    import sqlite3
    from visual_events import key
    view=sqlite3.connect(':memory:');view.row_factory=sqlite3.Row
    view.executescript("""
        CREATE TABLE observations(source TEXT,at REAL);
        CREATE TABLE differences(id TEXT PRIMARY KEY,source TEXT,at REAL,started REAL,reported REAL,score REAL,phase TEXT,note TEXT);
    """)
    summary={}
    try:
        for src in names:
            rows,times,stats=replay(state,src,left,right,allowed)
            summary[src]=stats
            with view:
                view.executemany('insert into observations values(?,?)',((src,t)for t in times))
                for raw in rows:
                    doc={k:v for k,v in raw.items()if k!='id'}
                    # Mint a distinct analysis ID even when a live observer once saw this sequence.
                    doc['analysisOrigin']='retrospective-existing-frames'
                    doc['id']=key(doc)
                    view.execute('insert into differences values(?,?,?,?,?,?,?,?)',
                      (doc['id'],src,stamp(doc['laterCheckedAt']),stamp(doc['startAt']),time.time(),doc['score'],doc['measured']['status'],sw.canonical(doc)))
        return view,summary
    except Exception:
        view.close()
        raise

def plan(state,file,names,left,right,known,args,allowed):
    """Choose an existing rolling slice or an earlier retrospective slice. Never silently drop a time range."""
    import math
    sliver=25.
    original=sa.retention(state,ring.RETENTION)
    horizon=time.time()-original
    live_cut=known-ring.AUDIO_RETENTION+sliver
    available=max(left,horizon)
    # A fresh grouped selection uses the rolling index for the normal recent period.
    # When the media policy is shorter than the numerical index, keep the index available.
    if file.is_file() and right>live_cut:
        use_old=False
        start=max(left,live_cut)
    elif right>available:
        use_old=True
        start=max(available,right-120.)
    else:return None
    earlier=None
    if start>available+.001:
        earlier={k:args[k]for k in ('sources','limit','allPatches','region')if k in args}
        earlier.update(kind='visual-changes',timeRange=dict(startAt=when(available),endAt=when(start)),
                       sources=list(names),knownAt=when(known))
    return dict(retrospective=use_old,start=start,next=earlier,availableFrom=when(max(left,min(horizon,live_cut))))
