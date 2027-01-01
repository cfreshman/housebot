"""Verify actual native Hydra geometry output for any completed calibrated depth partition."""
from pathlib import Path
import hashlib,json,argparse,datetime
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def verify(root):
 d=Path(root).resolve(); inp=d/'verified-depth'; m=json.loads((inp/'manifest.json').read_text()); gpath=d/'actual-output/native-dsg.json';log=d/'actual-native.log';g=json.loads(gpath.read_text())
 result=next(x for x in log.read_text().splitlines() if x.startswith('RESULT '))
 z=result.split(); nums={z[i]:int(z[i+1]) for i in range(1,len(z),2)}
 assert nums['accepted']==len(m['views']) and len(m['views'])>0 and nums['semantics']==0
 nodes={str(n['id']):n for n in g['nodes']}
 assert len(nodes)==len(g['nodes']) and len(g['edges'])==nums['edges'] and sum(n['layer']==3 for n in nodes.values())==nums['places'] and sum(n['layer']==4 for n in nodes.values())==nums['rooms']
 assert all(str(e['source']) in nodes and str(e['target']) in nodes for e in g['edges'])
 basis={**m['identity'],'sourceArchiveSha256':sha(d/'hydra-depth-only-input.zip'),'sourceManifestSha256':sha(inp/'manifest.json'),'nativeExeSha256':sha(d/'build/native_depth_room'),'nativeSourceSha256':sha(d/'run.cpp'),'nativeBuildSha256':sha(d/'CMakeLists.txt'),'upstreamCommit':'2e58a35baea629eee8838409771876acff015daf','profile':'native projective depth-only integration, native mesh/GVD/RoomFinder defaults in unscaled map frame; no semantic or color observations'}
 key=hashlib.sha256(json.dumps(basis,sort_keys=True,separators=(',',':')).encode()).hexdigest()
 receipt={'schema':1,'kind':'candidate-native-hydra-room-place-geometry','candidateKey':key,'identity':basis,'candidateFrameSha256':basis['candidateFrameSha256'],'captureSession':basis['captureSession'],'captureTime':None,'metric':False,'units':'unscaled joint COLMAP candidate map units','isAuthoritative':False,'mapModified':False,'semanticLabels':False,'rooms':nums['rooms'],'places':nums['places'],'edges':nums['edges'],'tsdfBlocks':nums['tsdf_blocks'],'sourceViews':nums['accepted'],'validDepthPixels':sum(r['validPixels'] for r in m['views']),'processedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'artifacts':[{'name':'native-dsg.json','sha256':sha(gpath)},{'name':'native-log.txt','sha256':sha(log)}]}
 (d/'actual-output/receipt.json').write_text(json.dumps(receipt,indent=2))
 return {k:receipt[k] for k in ('candidateKey','rooms','places','edges','sourceViews','validDepthPixels','tsdfBlocks')}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',required=True);a=p.parse_args();print(json.dumps(verify(a.root)))

