"""Lossless exact calibrated depth only transfer to a geometry provider. No raw RGB."""
from native_room_graph_candidate import read,digest,canonical,timeline
from pathlib import Path
import argparse,hashlib,json,math,zipfile

def prepare(job,out):
    import numpy as np,psutil
    from scipy.spatial.transform import RigidTransform,Rotation
    p=psutil.Process()
    if hasattr(psutil,'BELOW_NORMAL_PRIORITY_CLASS'):p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    else:p.nice(10)
    job=Path(job).resolve();spec=read(job/'job.json');ident=spec['identity'];dr=job/'calibrated-depth/plane-sweep-receipt.json';status=read(job/'status.json');depth=read(dr); depth_sha=digest(dr)
    assert status['calibratedDepthReceipt']['sha256']==depth_sha and depth['sourceJobId']==spec['jobId'] and depth['candidateFrameSha256']==ident['candidateFrameSha256']
    timing_path,timing=timeline(job,spec,dr);assert timing is not None
    views={int(r['imageId']):r for r in timing['views']};source={int(r['id']):r for r in spec['imageEvidence'] if r['role']=='train'};drows={int(r['image_id']):r for r in depth['viewrows']}
    assert set(views)==set(source)==set(drows) and len(views)==depth['reference_views']
    base={'sourceJobSha256':digest(job/'job.json'),'sourceDepthReceiptSha256':depth_sha,'sourceTimingReceiptSha256':digest(timing_path),'candidateFrameSha256':ident['candidateFrameSha256'],'captureSession':ident['captureSession'],'sourceCaptureManifestSha256':timing['captureManifestSha256'],'captureTime':None,'units':'unscaled candidate map units','scope':'exact current partition, calibrated depth geometry only; no raw color or semantics'}
    rows=[];lines=[];mem=[]
    assert not out.exists()
    with zipfile.ZipFile(out,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=1) as archive:
        for i in sorted(views,key=lambda x:views[x]['derivedTimelineNs']):
            v=views[i];row=drows[i];own=source[i];path=(dr.parent/row['file']).resolve()
            assert path.is_relative_to(dr.parent) and row['sha256']==digest(path)==v['depthArtifactSha256'] and row['sourceSha256']==own['sha256']==v['sourceImageSha256'] and row['sourceImageName']==own['name']
            with np.load(path) as q:
                z=q['depth'];valid=q['valid'];K=q['K'];R=q['R'];t=q['t'];assert str(q['source_sha256'])==own['sha256'];assert int(valid.sum())==row['valid_pixel_count'] and valid.any() and np.isfinite(z[valid]).all() and (z[valid]>0).all()
                h,w=z.shape;assert K.shape==(3,3) and np.isfinite(K).all() and K[0,0]>0 and K[1,1]>0
                pose=RigidTransform.from_components(t,Rotation.from_matrix(R)).inv();xyz,rotation=pose.as_components();quat=rotation.as_quat()[[3,0,1,2]]
                lo=float(z[valid].min())*.999;rx=max(abs(K[0,2]/K[0,0]),abs((w-1-K[0,2])/K[0,0]));ry=max(abs(K[1,2]/K[1,1]),abs((h-1-K[1,2])/K[1,1]));hi=float(z[valid].max())*math.sqrt(1+rx*rx+ry*ry)*1.001
                data=np.where(valid,z,0).astype('<f4').tobytes();name=f'{i}.depth.f32le'
                archive.writestr(name,data)
                lines.append(' '.join(map(str,[v['derivedTimelineNs'],name,w,h,K[0,0],K[1,1],K[0,2],K[1,2],lo,hi,*xyz,*quat])))
                rows.append({'imageId':i,'sourceImageSha256':own['sha256'],'sourceDepthArtifactSha256':row['sha256'],'sourcePts':v['sourcePts'],'derivedTimelineNs':v['derivedTimelineNs'],'rasterSha256':hashlib.sha256(data).hexdigest(),'rasterFile':name,'validPixels':int(valid.sum()),'width':w,'height':h,'K':K.tolist(),'R':R.tolist(),'t':t.tolist()})
            mem.append(int(psutil.virtual_memory().available//(1024*1024)))
            if len(rows)%10==0:print('PACK',len(rows),'freeMiB',mem[-1],flush=True)
        frames=('\n'.join(lines)+'\n').encode();archive.writestr('frames.tsv',frames)
        archive.writestr('manifest.json',json.dumps({'identity':base,'framesSha256':hashlib.sha256(frames).hexdigest(),'views':rows,'minimumAvailableMiB':min(mem)},separators=(',',':')))
    print(json.dumps({'archiveSha256':digest(out),'bytes':out.stat().st_size,'views':len(rows),'validPixels':sum(x['validPixels'] for x in rows),'minimumAvailableMiB':min(mem)}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--job',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();prepare(a.job,a.out)

