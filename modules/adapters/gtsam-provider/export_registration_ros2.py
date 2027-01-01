"""Offline actual accepted-frame ROS2 Jazzy typed evidence bag; no live publisher."""
from pathlib import Path
import argparse,hashlib,json,sys,time,os,tempfile
from query_registration_graph import query
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def export(state,sources,wheels,out):
    sys.path.insert(0,str(wheels.resolve()))
    from rosbags.typesys import get_typestore,Stores
    from rosbags.rosbag2 import Writer,Reader
    import importlib.metadata,dataclasses
    store=get_typestore(Stores.ROS2_JAZZY);types=store.types;version=importlib.metadata.version('rosbags')
    typ='tf2_msgs/msg/TFMessage';ptyp='std_msgs/msg/String'
    rows=query(state,sources,representation='ros2')['ros2Evidence'];assert rows
    basis={'sourceAuthoritySnapshotSha256':sorted({r['provenance']['sourceAuthoritySnapshotSha256'] for r in rows}),'sourceObservationFrames':sorted(r['provenance']['currentObservationFrameSha256'] for r in rows),'evidenceSha256':hashlib.sha256(canonical(rows)).hexdigest(),'producerSha256':sha(Path(__file__)),'provider':{'rosbags':version,'typestore':'ROS2_JAZZY'}}
    key=hashlib.sha256(canonical(basis)).hexdigest();d=Path(out)/key;receipt=d/'receipt.json'
    if receipt.is_file():
        r=json.loads(receipt.read_bytes());assert r['identity']==basis
        for name,expected in r['artifacts'].items():assert sha(d/name)==expected
        return r
    target=d;target.parent.mkdir(parents=True,exist_ok=True);work=tempfile.TemporaryDirectory(prefix='.ros2-evidence-',dir=target.parent);d=Path(work.name);receipt=d/'receipt.json';(d/'typed-evidence.json').write_bytes(canonical(rows))
    def obj(name,**fields):return types[name](**fields)
    def transform(m):
        header=m['header'];st=header['stamp'];t=m['transform']
        return obj('geometry_msgs/msg/TransformStamped',header=obj('std_msgs/msg/Header',stamp=obj('builtin_interfaces/msg/Time',**st),frame_id=header['frame_id']),child_frame_id=m['child_frame_id'],transform=obj('geometry_msgs/msg/Transform',translation=obj('geometry_msgs/msg/Vector3',**t['translation']),rotation=obj('geometry_msgs/msg/Quaternion',**t['rotation'])))
    def wire_body(v):
        if isinstance(v,dict):return {k:wire_body(x) for k,x in v.items() if k!='__msgtype__'}
        if isinstance(v,list):return [wire_body(x) for x in v]
        return v
    expected=[];decoded=[];started=time.perf_counter()
    bagpath=d/'registration-observed-evidence-bag'
    with Writer(bagpath,version=9) as bag:
        tf=bag.add_connection('/housebot/evidence/nonmetric_observed_tf',typ,typestore=store)
        evidence=bag.add_connection('/housebot/evidence/nonmetric_observed_tf_provenance',ptyp,typestore=store)
        for r in rows:
            transforms=r['message']['transforms'];stamp=transforms[0]['header']['stamp'];assert all(t['header']['stamp']==stamp for t in transforms)
            record=stamp['sec']*1_000_000_000+stamp['nanosec'];body=obj(typ,transforms=[transform(m) for m in transforms]);provenance=canonical({'source':r['source'],'provenance':r['provenance']}).decode()
            assert wire_body(dataclasses.asdict(body))==r['message']
            for connection,value,msgtype in ((tf,body,typ),(evidence,obj(ptyp,data=provenance),ptyp)):
                wire=bytes(store.serialize_cdr(value,msgtype));bag.write(connection,record,wire);expected.append((connection.topic,record,wire))
    with Reader(bagpath) as bag:
        for conn,stamp,raw in bag.messages():
            wire=bytes(raw);value=store.deserialize_cdr(wire,conn.msgtype)
            decoded.append((conn.topic,stamp,wire))
            assert bytes(store.serialize_cdr(value,conn.msgtype))==wire
            if conn.msgtype==typ:
                assert any(wire_body(dataclasses.asdict(value))==r['message'] for r in rows)
            else:assert any(value.data==canonical({'source':r['source'],'provenance':r['provenance']}).decode() for r in rows)
    assert sorted(decoded)==sorted(expected)
    artifacts={p.relative_to(d).as_posix():sha(p) for p in d.rglob('*') if p.is_file()}
    result={'schema':1,'kind':'standard-ros2-current-registration-observed-evidence','candidateKey':key,'identity':basis,'sources':len(rows),'typedTFMessages':len(rows),'typedTransformStamped':sum(len(r['message']['transforms']) for r in rows),'provenanceMessages':len(rows),'rosbagRecords':len(decoded),'exactCDRRoundtrip':len(decoded),'recordTimeBasis':'existing observedAt receipt UTC, not optical exposure','metric':False,'nativeTfPublications':0,'isAuthoritative':False,'mapModified':False,'elapsedSeconds':time.perf_counter()-started,'artifacts':artifacts}
    receipt.write_bytes(canonical(result));os.replace(d,target);work.cleanup();return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',type=Path,required=True);p.add_argument('--source',action='append',required=True);p.add_argument('--wheels',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();print(json.dumps(export(a.state,a.source,a.wheels,a.out),separators=(',',':')))

