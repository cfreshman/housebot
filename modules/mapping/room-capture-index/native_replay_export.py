"""Native standard candidate replay export for the current scan mapping lifecycle.
COLMAP reads existing registered geometry; Rerun and Rosbags write local debug/replay evidence.
No media, new solver, map promotion, or capture-time/metric claims.
"""
from pathlib import Path
import argparse, hashlib, importlib.metadata, json, sys, time, datetime, os

def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()

def export_candidate(job, products=None):
    job=Path(job).resolve(); candidate=job.parents[1]; spec=json.loads((job/'job.json').read_text(encoding='utf-8-sig')); identity=spec['identity']
    model=(candidate/spec['candidateModel']).resolve(); alignment=(candidate/spec['alignment']).resolve()
    sparse={k:digest(model/k) for k in identity['sparseSha256']}
    assert sparse==identity['sparseSha256'] and digest(alignment)==identity['alignmentSha256']
    frame=identity['candidateFrameSha256']
    records={'job':(job/'job.json',{'jobId':spec['jobId'],'identity':identity,'candidateModel':spec['candidateModel'],'alignment':spec['alignment']}),'alignment':(alignment,json.loads(alignment.read_text(encoding='utf-8-sig')))}
    # Native product receipts are separate evidence; don't assume the dense stage
    # has finished or that historical surface coverage belongs to the latest epoch.
    for label, path in (products or {}).items():
        path=Path(path).resolve(); record=json.loads(path.read_text(encoding='utf-8-sig'))
        evidence=record.get('evidence',{})
        if label in ('surface','occupancy'):
            assert evidence.get('candidateFrameSha256',evidence.get('candidateMapFrameSha256'))==frame
            assert record['isAuthoritative'] is False
            for a in record.get('artifacts',[]): assert digest(path.parent/a['name'])==a['sha256']
        records[label]=(path,record)
    inputs={k:digest(p) for k,(p,_) in records.items()}; versions={'pycolmap':'4.2.1','rosbags':'0.11.11','rerun-sdk':'0.47.0'}
    basis={'candidateFrameSha256':frame,'sourceSparseSha256':sparse,'inputReceiptSha256':inputs,'producerSha256':digest(Path(__file__)),'providers':versions}
    key=hashlib.sha256(json.dumps(basis,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    output=candidate/'rosbags-candidates'/key; receipt=output/'receipt.json'
    if receipt.is_file():
        result=json.loads(receipt.read_text()); assert result['identity']==basis
        for name, sha in result['outputSha256'].items(): assert digest(output/name)==sha
        return receipt
    # Existing isolated provider wheel directory is local config; no dependencies
    # loaded into the existing mapping process until this provider is invoked.
    wheels=Path(__file__).resolve().parents[1]/'standard-core-infrastructure-20261231/native-replay'
    sys.path[:0]=[str(wheels/'wheels'),str(wheels/'colmap-wheel')]
    os.environ.setdefault('RERUN_ANALYTICS_ENABLED','false')
    import numpy as np, pycolmap as pc, rerun as rr, psutil
    from rosbags.rosbag2 import Writer, Reader
    from rosbags.typesys import get_typestore, Stores
    for lib,version in versions.items(): assert importlib.metadata.version(lib)==version
    t0=time.perf_counter(); export_ns=time.time_ns(); exported=datetime.datetime.fromtimestamp(export_ns/1e9,datetime.timezone.utc).isoformat()
    rec=pc.Reconstruction(str(model)); ids=rec.reg_image_ids(); points=np.stack([p.xyz for p in rec.points3D.values()]); assert len(ids)>0 and len(points)>0
    output.mkdir(parents=True,exist_ok=False)
    rr.init('housebot_room_candidate_replay',strict=True,spawn=False); rr.set_log_time_enabled(False); rr.save(output/'room-unscaled.rrd')
    name='candidate_'+frame; rr.log('room/candidate',rr.CoordinateFrame(name),static=True)
    rr.log('room/candidate/points',rr.Points3D(points),rr.CoordinateFrame(name),static=True)
    store=get_typestore(Stores.ROS2_JAZZY); typ='std_msgs/msg/String'; msg=store.types[typ]; expected=[]
    common={'candidateFrameSha256':frame,'metric':False,'units':'unscaled COLMAP candidate map units','captureTime':None,'captureClockDomain':None,'recordTimeBasis':'export processing, not physical capture','isAuthoritative':False,'exportedAt':exported}
    with Writer(output/'room-evidence-bag',version=9) as bag:
        transform=bag.add_connection('/housebot/geometry/nonmetric_transform',typ,typestore=store)
        evidence=bag.add_connection('/housebot/geometry/receipt',typ,typestore=store)
        def write(connection, body):
            encoded=json.dumps(body,sort_keys=True,separators=(',',':'),allow_nan=False); bag.write(connection,export_ns,store.serialize_cdr(msg(encoded),typ)); expected.append((connection.topic,export_ns,encoded))
        for label,(path,data) in records.items():
            body=dict(common,kind='source_receipt',name=label,sourceReceiptSha256=inputs[label],sourcePayload=data)
            write(evidence,body); rr.log('room/receipts/'+label,rr.TextLog(json.dumps(body,sort_keys=True)),static=True)
        for id in sorted(ids):
            im=rec.images[id]; camera=rec.cameras[im.camera_id]; pose=im.cam_from_world().inverse(); xyz=pose.translation.tolist(); quat=pose.rotation.quat.tolist(); child='optical_'+str(id)
            body=dict(common,kind='camera_calibration_transform',sourceReceiptSha256=inputs['job'],imageId=id,calibrationId=im.camera_id,cameraModel=camera.model.name,intrinsics=camera.params.tolist(),width=camera.width,height=camera.height,translation=xyz,quaternionXyzw=quat,parentFrame=name,childFrame=child,transformDirection='parent_from_child')
            write(transform,body)
            rr.log('room/candidate/transforms/'+child,rr.Transform3D(translation=xyz,quaternion=rr.Quaternion(xyzw=quat),relation=rr.TransformRelation.ParentFromChild,parent_frame=name,child_frame=child),static=True)
            rr.log('room/calibration/'+child,rr.TextLog(json.dumps(body,sort_keys=True)),static=True)
    rr.disconnect(); actual=[]
    with Reader(output/'room-evidence-bag') as bag:
        for c,stamp,data in bag.messages():actual.append((c.topic,stamp,store.deserialize_cdr(data,c.msgtype).data))
    assert sorted(actual)==sorted(expected)
    files=[p for p in output.rglob('*') if p.is_file()]
    result={'schema':1,'kind':'standard-local-map-evidence-replay','candidateKey':key,'identity':basis,'candidateFrameSha256':frame,'cameraTransforms':len(ids),'sparsePoints':len(points),'rosbagRecords':len(actual),'exactRoundtrip':len(actual),'metric':False,'captureTime':None,'nativeTfPublications':0,'isAuthoritative':False,'mapModified':False,'elapsedSeconds':time.perf_counter()-t0,'processRssMiB':psutil.Process().memory_info().rss/2**20,'outputSha256':{str(p.relative_to(output)):digest(p) for p in files}}
    tmp=receipt.with_suffix('.tmp');tmp.write_text(json.dumps(result,indent=2));os.replace(tmp,receipt)
    return receipt

def main():
    p=argparse.ArgumentParser();p.add_argument('--job',type=Path,required=True);p.add_argument('--product',action='append',default=[]);a=p.parse_args();products=dict(x.split('=',1) for x in a.product);r=export_candidate(a.job,products);print(json.dumps({'receipt':str(r),**json.loads(r.read_text())}))
if __name__=='__main__':main()
