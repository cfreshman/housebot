"""Reopen only an exact prior native-transport selection, never a nearby camera frame."""
from collections import defaultdict
from sample_lineage import us
import camera_replay
import local_clip_broker as ring
import sensor_archive as archive
import sensory_workspace as sw
import time

def native(view):
    return bool(view.get('nativeTransport')or view.get('replayOrigin')=='archived-native-transport-redecode')

def compatible(view,meta):
    return (view.get('replayOrigin')==meta.get('replayOrigin')=='archived-native-transport-redecode'
        and view.get('originalSampledJpeg')is False and meta.get('originalSampledJpeg')is False
        and view.get('worldGeometryEligible')is False and meta.get('worldGeometryEligible')is False
        and view.get('nativeTransport')==meta.get('nativeTransport')
        and view.get('captureClock')==meta.get('captureClock')
        and camera_replay.identity(view)==camera_replay.identity(meta))

def recover(state,views,allowed):
    from native_video_replay import native_frames,MAX_QUERY
    bysource=defaultdict(list);results={}
    for v in views:
        src=v['source'];sw._scope([src],allowed)
        if (not native(v)or v.get('annotated')or v.get('legacyArchiveInput') or not camera_replay.directory(state,src)):continue
        t=us(v['observedAt'])/1e6
        if 0<=time.time()-t<archive.WEEK:bysource[src].append((t,v))
    for src,entries in bysource.items():
        entries.sort(key=lambda r:r[0]);i=0
        while i<len(entries):
            j=i+1
            # The source selector gives each query its own sampling phase. Reuse
            # the first selected instant and separate groups of closer samples.
            while (j<len(entries)and entries[j][0]-entries[i][0]+.000004<MAX_QUERY
                   and entries[j][0]-entries[j-1][0]>=.5):j+=1
            requested=entries[i:j];i=j
            def decode(items):
                return native_frames(state,src,items[0][0]-.000001,items[-1][0]+.000002,sample_hz=2)
            def take(v,candidates):
                matches=[(m,raw)for _,m,raw in candidates if compatible(v,m)and ring.digest(raw)==m['sha256']]
                if len(matches)!=1:return False
                if not camera_replay.directory(state,src)or time.time()-us(v['observedAt'])/1e6>=archive.WEEK:return False
                results[camera_replay.identity(v)]=matches[0]
                return True
            original=decode(requested)
            for t,v in requested:
                if not take(v,original)and len(requested)>1:take(v,decode([(t,v)]))
    return results
