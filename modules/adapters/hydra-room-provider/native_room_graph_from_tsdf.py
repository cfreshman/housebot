from native_room_graph_candidate import read,digest,canonical,timeline
from pathlib import Path
import argparse,hashlib,json,tempfile,subprocess,datetime,os,shutil

def candidate(job,grid_receipt,provider):
    job=Path(job).resolve();gp=Path(grid_receipt).resolve();provider=Path(provider).resolve();root=job.parents[1]
    spec=read(job/'job.json');ident=spec['identity'];config=read(provider);status=read(job/'status.json')
    dr=job/'calibrated-depth/plane-sweep-receipt.json';depth=read(dr);depth_sha=digest(dr)
    assert status['calibratedDepthReceipt']['sha256']==depth_sha and depth['sourceJobId']==spec['jobId'] and depth['candidateFrameSha256']==ident['candidateFrameSha256']
    sparse={k:digest(root/spec['candidateModel']/k) for k in ident['sparseSha256']}
    assert sparse==ident['sparseSha256']==depth['sourceSparseSha256'] and hashlib.sha256(canonical(sparse)).hexdigest()==ident['candidateFrameSha256']
    timing_path,timing=timeline(job,spec,dr)
    if not timing:return {'phase':'native-room-place-awaiting-exact-current-timeline'}
    grid=read(gp);grid_file=Path(grid['gridFile']).resolve()
    assert gp.is_relative_to(job/'native-tsdf-grid') and grid_file.parent==gp.parent and digest(grid_file)==grid['gridSha256']
    assert grid['candidateFrameSha256']==ident['candidateFrameSha256'] and grid['isAuthoritative'] is False and grid['mapModified'] is False
    surface=Path(read(job/'temporal-mapping-status.json')['products']['surface']).resolve()
    assert surface.is_relative_to(root/'voxblox-candidates') and digest(surface)==grid['sourceSurfaceReceiptSha256']
    sr=read(surface);a=next(a for a in sr['artifacts'] if a['name']=='tsdf.vxblx')
    assert a['sha256']==grid['sourceTsdfSha256']==digest(surface.parent/a['name'])
    views={int(r['imageId']):r for r in timing['views']};source={int(r['id']):r for r in spec['imageEvidence'] if r['role']=='train'};drows={int(r['image_id']):r for r in depth['viewrows']}
    assert set(views)==set(source)==set(drows) and len(views)==depth['reference_views']
    latest=max(views,key=lambda i:views[i]['derivedTimelineNs']);v=views[latest];row=drows[latest];own=source[latest];p=(dr.parent/row['file']).resolve()
    assert p.is_relative_to(dr.parent) and row['sha256']==digest(p)==v['depthArtifactSha256'] and row['sourceSha256']==own['sha256']==v['sourceImageSha256']
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0);prefix=['wsl.exe','-d',config['wslDistro'],'--'];exe=config['importExecutable']
    assert subprocess.check_output(prefix+['sha256sum',exe],text=True,creationflags=flags).split()[0]==config['importSha256']
    basis={'sourceJobSha256':digest(job/'job.json'),'sourceDepthReceiptSha256':depth_sha,'sourceTimingReceiptSha256':digest(timing_path),'sourceCaptureManifestSha256':timing['captureManifestSha256'],'candidateFrameSha256':ident['candidateFrameSha256'],'sourceSparseSha256':sparse,'sourceGridReceiptSha256':digest(gp),'sourceGridSha256':grid['gridSha256'],'sourceTsdfSha256':grid['sourceTsdfSha256'],'sourceSurfaceReceiptSha256':digest(surface),'nativeExeSha256':config['importSha256'],'providerSha256':digest(Path(__file__)),'upstreamCommit':config['upstreamCommit'],'profile':'native Hydra mesh, GVD and RoomFinder on exact imported weighted Voxblox grid; default native geometry lengths scaled to source voxel size'}
    key=hashlib.sha256(canonical(basis)).hexdigest();output=root/'hydra-room-place-candidates'/key;receipt=output/'receipt.json'
    if receipt.is_file():
        r=read(receipt);assert r['identity']==basis
        for a in r['artifacts']:assert digest(output/a['name'])==a['sha256']
        return {'phase':'native-room-place-candidate-ready','receipt':str(receipt),'sha256':digest(receipt),'places':r['places'],'rooms':r['rooms'],'edges':r['edges']}
    import numpy as np
    from scipy.spatial.transform import RigidTransform,Rotation
    with np.load(p) as q:
        assert str(q['source_sha256'])==own['sha256'];pose=RigidTransform.from_components(q['t'],Rotation.from_matrix(q['R'])).inv()
        xyz,rotation=pose.as_components();quat=rotation.as_quat()[[3,0,1,2]]
    def linux(path):return subprocess.check_output(prefix+['wslpath','-a',path.as_posix()],text=True,creationflags=flags).strip()
    with tempfile.TemporaryDirectory(prefix='native-hydra-import-',dir=job) as tmp:
        result=Path(tmp)/'output'
        proc=subprocess.run(prefix+['env','LD_LIBRARY_PATH='+config['libraryPath'],exe,linux(grid_file),linux(result),str(v['derivedTimelineNs']),*map(str,xyz),*map(str,quat),ident['candidateFrameSha256']],capture_output=True,text=True,creationflags=flags)
        if proc.returncode:raise RuntimeError(proc.stdout[-6000:]+proc.stderr[-6000:])
        line=next(x for x in proc.stdout.splitlines() if x.startswith('RESULT '));vals=line.split();numbers={vals[i]:int(vals[i+1]) for i in range(1,len(vals),2)}
        assert numbers['blocks']==grid['blocks'] and numbers['observed_voxels']==grid['observedVoxels'] and numbers['semantics']==0
        graph=read(result/'native-dsg.json');nodes={str(n['id']):n for n in graph['nodes']};assert len(nodes)==len(graph['nodes']);assert len(graph['edges'])==numbers['edges'];assert sum(n['layer']==3 for n in nodes.values())==numbers['places'] and sum(n['layer']==4 for n in nodes.values())==numbers['rooms'];assert all(str(e['source']) in nodes and str(e['target']) in nodes for e in graph['edges'])
        output.mkdir(parents=True,exist_ok=False);shutil.copyfile(result/'native-dsg.json',output/'native-dsg.json');(output/'native-log.txt').write_text(proc.stdout+proc.stderr,encoding='utf-8')
        r={'schema':1,'kind':'candidate-native-hydra-room-place-geometry','candidateKey':key,'identity':basis,'candidateFrameSha256':ident['candidateFrameSha256'],'units':'unscaled joint COLMAP candidate map units','metric':False,'captureTime':None,'timeBasis':'source scan PTS timeline for deterministic native processing only','captureSession':ident['captureSession'],'isAuthoritative':False,'mapModified':False,'semanticLabels':False,'rooms':numbers['rooms'],'places':numbers['places'],'edges':numbers['edges'],'tsdfBlocks':numbers['blocks'],'observedVoxels':numbers['observed_voxels'],'sourceViews':len(views),'nativeBodyPoseSource':{'imageId':latest,'depthArtifactSha256':row['sha256'],'derivedTimelineNs':v['derivedTimelineNs']},'processedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'artifacts':[{'name':n,'sha256':digest(output/n)} for n in ('native-dsg.json','native-log.txt')]}
        temp=receipt.with_suffix('.tmp');temp.write_text(json.dumps(r,indent=2));os.replace(temp,receipt)
    return {'phase':'native-room-place-candidate-ready','receipt':str(receipt),'sha256':digest(receipt),'places':r['places'],'rooms':r['rooms'],'edges':r['edges']}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--job',type=Path,required=True);p.add_argument('--grid-receipt',type=Path,required=True);p.add_argument('--provider',type=Path,required=True);a=p.parse_args();print(json.dumps(candidate(a.job,a.grid_receipt,a.provider)))

