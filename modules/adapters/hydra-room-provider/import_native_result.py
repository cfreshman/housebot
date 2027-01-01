"""Verify and import a completed native geometry result into existing candidate storage."""
from native_room_graph_candidate import read,digest,canonical,timeline
from pathlib import Path
import argparse,hashlib,json,zipfile,tempfile,shutil
def ingest(job,archive):
    job=Path(job).resolve(); root=job.parents[1];spec=read(job/'job.json');ident=spec['identity'];dr=job/'calibrated-depth/plane-sweep-receipt.json'
    timing_path,timing=timeline(job,spec,dr);assert timing is not None
    with zipfile.ZipFile(archive) as z:
        assert set(z.namelist())=={'receipt.json','native-dsg.json','native-log.txt'} and len(z.namelist())==3
        receipt_data=z.read('receipt.json');r=json.loads(receipt_data);basis=r['identity']
        assert r['kind']=='candidate-native-hydra-room-place-geometry' and r['isAuthoritative'] is False and r['mapModified'] is False and r['metric'] is False and r['semanticLabels'] is False
        assert basis['sourceJobSha256']==digest(job/'job.json') and basis['sourceDepthReceiptSha256']==digest(dr) and basis['sourceTimingReceiptSha256']==digest(timing_path) and basis['sourceCaptureManifestSha256']==timing['captureManifestSha256']
        assert r['candidateFrameSha256']==basis['candidateFrameSha256']==ident['candidateFrameSha256'] and r['captureSession']==basis['captureSession']==ident['captureSession'] and r['sourceViews']==len(timing['views'])
        assert basis['sourceArchiveSha256']==digest(job/'hydra-depth-only-input.zip')
        key=hashlib.sha256(canonical(basis)).hexdigest();assert key==r['candidateKey']
        payload={a['name']:z.read(a['name']) for a in r['artifacts']};assert set(payload)=={'native-dsg.json','native-log.txt'}
        for a in r['artifacts']:assert hashlib.sha256(payload[a['name']]).hexdigest()==a['sha256']
        g=json.loads(payload['native-dsg.json']);nodes={str(n['id']):n for n in g['nodes']}
        assert len(nodes)==len(g['nodes']) and len(g['edges'])==r['edges'] and sum(n['layer']==3 for n in nodes.values())==r['places'] and sum(n['layer']==4 for n in nodes.values())==r['rooms'] and all(str(e['source']) in nodes and str(e['target']) in nodes for e in g['edges'])
        dest=root/'hydra-room-place-candidates'/key
        if not dest.exists():
            dest.mkdir(parents=True)
            for name,data in payload.items():(dest/name).write_bytes(data)
            (dest/'receipt.json').write_bytes(receipt_data)
        receipt=dest/'receipt.json';assert digest(receipt)==hashlib.sha256(receipt_data).hexdigest()
        for a in r['artifacts']:assert digest(dest/a['name'])==a['sha256']
    return {'receipt':str(receipt),'sha256':digest(receipt),'places':r['places'],'rooms':r['rooms'],'edges':r['edges']}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--job',type=Path,required=True);p.add_argument('--archive',type=Path,required=True);a=p.parse_args();print(json.dumps(ingest(a.job,a.archive)))

