"""Standard native Hydra room/place graph candidate from the existing current scan depth job.
Local transient raster preparation only; no new map authority, inferred identities, or semantic labels.
"""
from pathlib import Path
import argparse,hashlib,json,tempfile,subprocess,datetime,sys,os,math

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':')).encode()
def timeline(job,spec,dr):
    # The existing temporal provider already validates this exact current-only
    # partition, original scan sequence and source identity. Reuse its receipt,
    # not a separate timeline or asserted exposure clock.
    for path in job.glob('temporal-change-input-*/receipt.json'):
        r=read(path)
        if r.get('sourceDepthReceiptSha256')==digest(dr) and r.get('sourceJobSha256')==digest(job/'job.json') and r.get('candidateFrameSha256')==spec['identity']['candidateFrameSha256'] and r.get('captureTime') is None:
            return path,r
    return None,None

def candidate(job,provider,workroot):
    job=Path(job).resolve();provider=Path(provider).resolve();candidate_root=job.parents[1];spec=read(job/'job.json');ident=spec['identity'];config=read(provider);dr=job/'calibrated-depth/plane-sweep-receipt.json';status=read(job/'status.json')
    if not dr.is_file():return {'phase':'native-room-place-awaiting-calibrated-depth'}
    depth=read(dr);depth_sha=digest(dr)
    assert status['calibratedDepthReceipt']['sha256']==depth_sha and depth['sourceJobId']==spec['jobId'] and depth['candidateFrameSha256']==ident['candidateFrameSha256']
    sparse={k:digest(candidate_root/spec['candidateModel']/k) for k in ident['sparseSha256']};assert sparse==ident['sparseSha256']==depth['sourceSparseSha256'] and hashlib.sha256(canonical(sparse)).hexdigest()==ident['candidateFrameSha256']
    timing_path,timing=timeline(job,spec,dr)
    if not timing:return {'phase':'native-room-place-awaiting-exact-current-timeline','detail':'Existing scan chronology receipt not generated yet; no invented timestamps'}
    views={int(r['imageId']):r for r in timing['views']};source={int(r['id']):r for r in spec['imageEvidence'] if r['role']=='train'};drows={int(r['image_id']):r for r in depth['viewrows']}
    assert set(views)==set(source)==set(drows) and len(views)==depth['reference_views']
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0);prefix=['wsl.exe','-d',config['wslDistro'],'--'];exe=config['executable']
    if subprocess.check_output(prefix+['sha256sum',exe],text=True,creationflags=flags).split()[0]!=config['sha256']:raise ValueError('native room provider executable differs from verified build')
    basis={'sourceJobSha256':digest(job/'job.json'),'sourceDepthReceiptSha256':depth_sha,'sourceTimingReceiptSha256':digest(timing_path),'sourceCaptureManifestSha256':timing['captureManifestSha256'],'candidateFrameSha256':ident['candidateFrameSha256'],'sourceSparseSha256':sparse,'nativeExeSha256':config['sha256'],'providerSha256':digest(Path(__file__)),'upstreamCommit':config['upstreamCommit'],'profile':'upstream Hydra default geometry/GVD/room parameters in unscaled candidate units; full source partition, no semantic labels'}
    key=hashlib.sha256(canonical(basis)).hexdigest();output=candidate_root/'hydra-room-place-candidates'/key;receipt=output/'receipt.json'
    if receipt.is_file():
        ready=read(receipt);assert ready['identity']==basis
        for a in ready['artifacts']:assert digest(output/a['name'])==a['sha256']
        return {'phase':'native-room-place-candidate-ready','receipt':str(receipt),'sha256':digest(receipt),'places':ready['places'],'rooms':ready['rooms']}
    import numpy as np
    from scipy.spatial.transform import RigidTransform,Rotation
    workroot=Path(workroot).resolve();workroot.mkdir(parents=True,exist_ok=True);input_views=[]
    with tempfile.TemporaryDirectory(prefix='hydra-room-input-',dir=workroot) as tmp:
        temp=Path(tmp); data=temp/'raster';data.mkdir(); result=temp/'output'
        with (data/'frames.tsv').open('w',encoding='utf-8',newline='\n') as f:
            for i in sorted(views,key=lambda x:views[x]['derivedTimelineNs']):
                v=views[i]; row=drows[i]; own=source[i]; path=(dr.parent/row['file']).resolve();assert path.is_relative_to(dr.parent) and row['sha256']==digest(path)==v['depthArtifactSha256'];assert row['sourceSha256']==own['sha256']==v['sourceImageSha256'];assert row['sourceImageName']==own['name']
                with np.load(path) as q:
                    z=q['depth'];valid=q['valid'];K=q['K'];R=q['R'];t=q['t'];rgb=q['rgb'];assert str(q['source_sha256'])==own['sha256'];assert int(valid.sum())==row['valid_pixel_count'] and valid.any();assert np.isfinite(z[valid]).all() and (z[valid]>0).all();assert rgb.dtype==np.uint8 and rgb.shape==(*z.shape,3)
                    h,w=z.shape; assert K.shape==(3,3) and np.isfinite(K).all() and K[0,0]>0 and K[1,1]>0
                    pose=RigidTransform.from_components(t,Rotation.from_matrix(R)).inv();xyz,rotation=pose.as_components();quat=rotation.as_quat()[[3,0,1,2]]
                    # Native camera range covers all valid filtered source rays; no
                    # new clipping policy. Source data remain unscaled COLMAP units.
                    depth_min=float(z[valid].min());depth_max=float(z[valid].max());rx=max(abs(K[0,2]/K[0,0]),abs((w-1-K[0,2])/K[0,0]));ry=max(abs(K[1,2]/K[1,1]),abs((h-1-K[1,2])/K[1,1]));lo=depth_min*.999;hi=depth_max*math.sqrt(1+rx*rx+ry*ry)*1.001
                    df=f'{i}.depth.f32le';rf=f'{i}.rgb8';np.where(valid,z,0).astype('<f4').tofile(data/df);rgb.tofile(data/rf)
                    f.write(' '.join(map(str,[v['derivedTimelineNs'],df,rf,'rgb8',w,h,K[0,0],K[1,1],K[0,2],K[1,2],lo,hi,*xyz,*quat]))+'\n')
                    input_views.append({'imageId':i,'sourceImageSha256':own['sha256'],'depthArtifactSha256':row['sha256'],'sourcePts':v['sourcePts'],'sourceVideoSeconds':v['sourceVideoSeconds'],'derivedTimelineNs':v['derivedTimelineNs'],'depthRasterSha256':digest(data/df),'rgbRasterSha256':digest(data/rf),'validPixels':int(valid.sum()),'rangeMapUnits':[lo,hi]})
        def linux(path):return subprocess.check_output(prefix+['wslpath','-a',path.as_posix()],text=True,creationflags=flags).strip()
        # Existing native local WSL provider and installed libraries only; raw color
        # exists only for upstream RGB-D packet completeness and never leaves this host.
        process=subprocess.run(prefix+['env','LD_LIBRARY_PATH='+config['libraryPath'],exe,linux(data),linux(result)],capture_output=True,text=True,check=True,creationflags=flags)
        line=next(x for x in process.stdout.splitlines() if x.startswith('RESULT '));v=line.split();numbers={v[i]:int(v[i+1]) for i in range(1,len(v),2)};assert numbers['accepted']==len(views) and numbers['semantics']==0
        graph=read(result/'native-dsg.json');nodes={str(n['id']):n for n in graph['nodes']};assert len(nodes)==len(graph['nodes']);assert len(graph['edges'])==numbers['edges'];assert sum(n['layer']==3 for n in nodes.values())==numbers['places'] and sum(n['layer']==4 for n in nodes.values())==numbers['rooms'];assert all(str(e['source']) in nodes and str(e['target']) in nodes for e in graph['edges'])
        output.mkdir(parents=True,exist_ok=False);import shutil;shutil.copyfile(result/'native-dsg.json',output/'native-dsg.json');(output/'native-log.txt').write_text(process.stdout+process.stderr,encoding='utf-8')
        r={'schema':1,'kind':'candidate-native-hydra-room-place-geometry','candidateKey':key,'identity':basis,'candidateFrameSha256':ident['candidateFrameSha256'],'units':'unscaled joint COLMAP candidate map units','metric':False,'captureTime':None,'timeBasis':'source scan PTS timeline for deterministic native processing only','captureSession':ident['captureSession'],'isAuthoritative':False,'mapModified':False,'semanticLabels':False,'rooms':numbers['rooms'],'places':numbers['places'],'edges':numbers['edges'],'tsdfBlocks':numbers['tsdf_blocks'],'acceptedViews':numbers['accepted'],'inputViews':input_views,'processedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'artifacts':[{'name':n,'sha256':digest(output/n)} for n in ('native-dsg.json','native-log.txt')]}
        tmp_receipt=receipt.with_suffix('.tmp');tmp_receipt.write_text(json.dumps(r,indent=2));os.replace(tmp_receipt,receipt)
    return {'phase':'native-room-place-candidate-ready','receipt':str(receipt),'sha256':digest(receipt),'places':r['places'],'rooms':r['rooms'],'edges':r['edges']}

def main():
    p=argparse.ArgumentParser();p.add_argument('--job',type=Path,required=True);p.add_argument('--provider',type=Path,required=True);p.add_argument('--work-root',type=Path,required=True);a=p.parse_args();print(json.dumps(candidate(a.job,a.provider,a.work_root)))
if __name__=='__main__':main()
