"""Lossless native Voxblox grid export for existing Hydra candidate provider.
No resampling, raw imagery, or map authority. Unknown voxels retain native zero weight."""
import argparse,json,pathlib,struct,hashlib,subprocess,os
import numpy as np
def sha(p):
 with pathlib.Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def verify(path):
 dt=np.dtype([('index','<u2',(3,)),('distance','<f4'),('weight','<f4'),('color','u1',(4,))]);assert dt.itemsize==18
 seen=set();total=0
 with path.open('rb') as f:
  magic,voxel,side,truncation,blocks=struct.unpack('<8sfIfQ',f.read(28));assert magic==b'HBTSDF01' and voxel>0 and side>0 and truncation==np.float32(voxel*3)
  for _ in range(blocks):
   x,y,z,n=struct.unpack('<iiiI',f.read(16));assert (x,y,z) not in seen and n<=side**3;seen.add((x,y,z));raw=f.read(n*dt.itemsize);assert len(raw)==n*dt.itemsize
   v=np.frombuffer(raw,dtype=dt);idx=v['index'].astype(np.int32);assert (idx<side).all() and np.isfinite(v['distance']).all() and np.isfinite(v['weight']).all() and (v['weight']>0).all();assert len(np.unique(idx[:,0]+side*(idx[:,1]+side*idx[:,2])))==n;total+=n
  assert not f.read(1)
 return {'voxelSize':voxel,'voxelsPerSide':side,'truncationDistance':truncation,'blocks':blocks,'observedVoxels':total}
def main():
 a=argparse.ArgumentParser();a.add_argument('--surface',type=pathlib.Path,required=True);a.add_argument('--native',type=pathlib.Path,required=True);a.add_argument('--integrator-source',type=pathlib.Path,required=True);a.add_argument('--out',type=pathlib.Path,required=True);v=a.parse_args()
 rec=json.loads(v.surface.read_text());art=next(x for x in rec['artifacts'] if x['name']=='tsdf.vxblx');src=v.surface.parent/art['name'];assert rec['isAuthoritative'] is False and sha(src)==art['sha256'];assert 'c.default_truncation_distance=voxel*3' in v.integrator_source.read_text()
 identity={'sourceTsdfSha256':sha(src),'sourceSurfaceReceiptSha256':sha(v.surface),'candidateFrameSha256':rec['evidence']['candidateFrameSha256'],'nativeExporterSha256':sha(v.native),'integratorSourceSha256':sha(v.integrator_source),'adapterSha256':sha(pathlib.Path(__file__))};key=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest();out=v.out/key
 if (out/'receipt.json').is_file():
  receipt=json.loads((out/'receipt.json').read_text());assert all(receipt[k]==x for k,x in identity.items()) and sha(out/'tsdf.hbtsdf')==receipt['gridSha256'];print(json.dumps(receipt));return
 out.mkdir(parents=True,exist_ok=False);grid=out/'tsdf.hbtsdf'
 # Existing Windows native executable has MAX_PATH semantics; export first in an
 # isolated bounded work directory near the verified executable, then copy bytes.
 import tempfile,shutil
 with tempfile.TemporaryDirectory(prefix='grid-',dir=v.native.parent) as td:
  staged=pathlib.Path(td)/'grid.bin';p=subprocess.run([str(v.native.resolve()),str(src.resolve()),'--export',str(staged.resolve())],capture_output=True,text=True,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0));native=json.loads(p.stdout);checked=verify(staged);assert native['blocks']==checked['blocks'] and native['positiveVoxels']==checked['observedVoxels'];shutil.copyfile(staged,grid);assert sha(staged)==sha(grid)
 receipt={**identity,**checked,'gridSha256':sha(grid),'gridFile':str(grid.resolve()),'gridBytes':grid.stat().st_size,'nativeStatistics':native,'mapModified':False,'isAuthoritative':False,'authority':'native TSDF format conversion only; zero-weight unknown not free','receipt':str((out/'receipt.json').resolve())}
 (out/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt))
if __name__=='__main__':main()
