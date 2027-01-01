"""Offline native ROS2 TF2/Message Filters consumer of exact observed evidence.

No ROS node, discovery, subscriber, publisher, TF service, or live sensor access.
"""
from pathlib import Path
import argparse,hashlib,json,math
def run(evidence):
    from builtin_interfaces.msg import Time as RosTime
    from geometry_msgs.msg import TransformStamped
    from tf2_py import BufferCore
    from rclpy.time import Time
    from message_filters import SimpleFilter,TimeSynchronizer
    def typed(v):
        m=TransformStamped();m.header.frame_id=v['header']['frame_id'];m.child_frame_id=v['child_frame_id']
        m.header.stamp=RosTime(**v['header']['stamp'])
        for k,x in v['transform']['translation'].items():setattr(m.transform.translation,k,x)
        for k,x in v['transform']['rotation'].items():setattr(m.transform.rotation,k,x)
        return m
    def xyz(t):return [getattr(t.transform.translation,k) for k in ('x','y','z')]
    def quat(t):return [getattr(t.transform.rotation,k) for k in ('x','y','z','w')]
    rows=json.loads(evidence.read_bytes());results=[];camera_messages=[]
    for r in rows:
        prov=r['provenance'];assert prov['metric'] is False and len(r['message']['transforms'])==2
        a,b=[typed(t) for t in r['message']['transforms']];expected=typed(prov['expectedComposedTransform'])
        assert a.header.stamp==b.header.stamp==expected.header.stamp and a.child_frame_id==b.header.frame_id
        # Native BufferCore per retained source receipt, no time interpolation
        # across different camera observations and no static/live publisher.
        buffer=BufferCore();buffer.set_transform(a,'housebot-nonmetric-retained-evidence');buffer.set_transform(b,'housebot-nonmetric-retained-evidence')
        out=buffer.lookup_transform_core(expected.header.frame_id,expected.child_frame_id,Time.from_msg(expected.header.stamp))
        pos=math.dist(xyz(out),xyz(expected));q1,q2=quat(out),quat(expected);rot=min(math.dist(q1,q2),math.dist(q1,[-x for x in q2]))
        assert pos<1e-9 and rot<1e-9 and out.header.stamp==expected.header.stamp
        af,bf=SimpleFilter(),SimpleFilter();pair=TimeSynchronizer([af,bf],queue_size=1);got=[];pair.registerCallback(lambda *x:got.append(x))
        af.signalMessage(a);bf.signalMessage(b);assert len(got)==1
        camera_messages.append(b)
        results.append({'source':r['source'],'sourceAuthoritySnapshotSha256':prov['sourceAuthoritySnapshotSha256'],'sourceObservationFrameSha256':prov['currentObservationFrameSha256'],'translationErrorMapUnits':pos,'quaternionSignInvariantError':rot,'nativeExactSameReceiptPairs':len(got),'observationStampNs':str(Time.from_msg(b.header.stamp).nanoseconds),'captureTime':prov['captureTime']})
    # Cross-source exact receipt synchronization is intentionally not optical
    # synchronization. Native exact matching neither creates nor implies a
    # physical pair; the currently retained stamps can simply be different.
    inputs=[SimpleFilter() for _ in camera_messages];sync=TimeSynchronizer(inputs,queue_size=1);pairs=[];sync.registerCallback(lambda *msgs:pairs.append(msgs))
    for f,m in zip(inputs,camera_messages):f.signalMessage(m)
    stamps=[Time.from_msg(m.header.stamp).nanoseconds for m in camera_messages];assert len(pairs)==(1 if len(set(stamps))==1 else 0)
    return {'kind':'native-offline-tf2-registration-evidence-receipt','sourceEvidenceSha256':hashlib.sha256(evidence.read_bytes()).hexdigest(),'sourceCount':len(rows),'results':results,'crossSourceExactReceiptPairs':len(pairs),'crossSourceObservedStampSpanNs':str(max(stamps)-min(stamps)),'physicalSynchronizationClaim':False,'metric':False,'livePublishers':0,'liveSubscribers':0,'mapModified':False}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--evidence',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();r=run(a.evidence);a.out.write_text(json.dumps(r,indent=2));print(json.dumps(r,separators=(',',':')))

