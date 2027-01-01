"""Locate actual intervals the user can open for a four-frame comparison."""
from collections import defaultdict
from itertools import combinations
from contextlib import closing
from pathlib import Path
import endpoint_motion as motion
import cross_view_pose as geometry
import history_sensor as hist
import frame_timeline as ft
import sample_lineage as sl
import local_clip_broker as ring

def windows(state,records,candidates,cams,start,left,end):
    if len(records)<4:return {}
    file=Path(state)/'observations.sqlite'
    if not file.is_file():return {}
    relevant={src for src,t in records}
    with closing(hist.ro(file))as db:
        series={k:ft.stream(db,k,round(start*1.e9),round(end*1.e9))for k in cams if k in relevant}
    found=defaultdict(list)
    for a,b in combinations(sorted(relevant),2):
        # Use only already paired endpoints. Never recompute a new neighbor by
        # dropping a camera frame for which the detector had no landmarks.
        endpoints=sorted((x,y)for x,y in candidates if x[0]==a and y[0]==b and x in records and y in records)
        if len(endpoints)<2:continue
        data={a:[records[x]for x,y in endpoints],b:[records[y]for x,y in endpoints]}
        measured=geometry._compare(a,b,data)
        if not measured:continue
        link=motion.track_changes(measured,series,addresses=False)
        values=link['data']
        for change in values.get('displacements',[]):
            earlier,later=change['observedAt']
            latest=max(map(sl.us,later))
            if latest<round(left*1e6):continue
            first=min(map(sl.us,earlier))
            if latest-first>=round(1e6*ring.MAX_SECONDS):continue
            ids=tuple(values['frames'][n]['poseObservationId']for n in values['pairs'][change['laterPair']]['frames'])
            found[ids].append(dict(change,startUs=first,endUs=latest,cameras=[a,b]))
    return {ids:motion.representative(v)for ids,v in found.items()}

def query(item):
    return dict(kind='together',sources=item['cameras'],timeRange=dict(
        startAt=hist.when(item['startUs']/1e6),endAt=hist.when((item['endUs']+1)/1e6)))

def attach(rows,hints):
    windows={}
    for i,row in enumerate(rows):
        key=tuple(v['poseObservationId']for v in row['views'])
        if key in hints:
            row['inspectMovement']=query(hints[key])
            windows[i]=hints[key]
    return windows
