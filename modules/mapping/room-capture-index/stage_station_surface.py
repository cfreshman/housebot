"""Convert a compared native measured mesh to existing Station binary PLY layout.
Coordinates map through exact joint->incumbent->Station->normal Gaussian local
transforms. No geometry algorithm, no topology edits, no authority publication.
"""
import argparse,hashlib,json,pathlib,os,tempfile
import numpy as np,trimesh
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def export(mesh,alignment,ref,normal,out):
 V=np.asarray(mesh.vertices)
 R=np.asarray(alignment['rotation']);t=np.asarray(alignment['translation']);s=float(alignment['scale']);B=np.asarray(ref['basis']);c=np.asarray(ref['center'])
 display=(s*V@R.T+t-c)@B
 return export_display(mesh,display,normal,out)
def export_display(mesh,display,normal,out):
 V=np.asarray(mesh.vertices);F=np.asarray(mesh.faces);C=np.asarray(mesh.visual.vertex_colors)
 if not (len(V) and len(F) and len(C)==len(V)):raise ValueError('Expected measured colored triangles')
 M=np.asarray(normal['matrix_column_vector'])
 normal_local=(display-M[:3,3])@np.linalg.inv(M[:3,:3]).T
 if not np.allclose(normal_local@M[:3,:3].T+M[:3,3],display,atol=1e-7):raise ValueError('Inconsistent display transform')
 if not (np.isfinite(normal_local).all() and F.shape[1]==3 and F.min()>=0 and F.max()<len(V)):raise ValueError('Invalid geometry')
 verts=np.empty(len(V),dtype=[('xyz','<f4',(3,)),('rgb','u1',(3,))]);verts['xyz']=normal_local;verts['rgb']=C[:,:3]
 faces=np.empty(len(F),dtype=[('n','u1'),('indices','<i4',(3,))]);faces['n']=3;faces['indices']=F
 head=f'ply\nformat binary_little_endian 1.0\nelement vertex {len(V)}\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nelement face {len(F)}\nproperty list uchar int vertex_indices\nend_header\n'.encode()
 with out.open('xb') as f:f.write(head);f.write(verts.tobytes());f.write(faces.tobytes())
 check=trimesh.load(out,force='mesh',process=False)
 if len(check.vertices)!=len(V) or len(check.faces)!=len(F) or not np.array_equal(np.asarray(check.faces),F) or not np.array_equal(np.asarray(check.visual.vertex_colors)[:,:3],C[:,:3]) or not np.allclose(check.vertices,normal_local,atol=2e-6):
  raise ValueError('Station format roundtrip mismatch')
 return {'vertices':len(V),'faces':len(F),'bytes':out.stat().st_size,'sha256':sha(out),'displayBounds':[display.min(0).tolist(),display.max(0).tolist()]}
def publish_current(pointer,normal_path,out):
 """Project the authoritative current native mesh into the existing private Station format.
 No topology edits, new geometry algorithm or source authority changes.
 """
 pointer=pointer.resolve(); before=sha(pointer); a=json.loads(pointer.read_bytes())
 if a.get('kind')!='accepted-current-room-map' or not a.get('isAuthoritative'):raise ValueError('Expected accepted current map')
 meshref=next(x for x in a['canonicalAssets'] if x['name']=='composed-native-candidate.ply')
 meshpath=pathlib.Path(meshref['path']);tf=pathlib.Path(a['frameTransform']['path']);comp=pathlib.Path(a['sourceCompositionReceipt']['path'])
 if sha(meshpath)!=meshref['sha256'] or meshpath.stat().st_size!=meshref['bytes'] or sha(tf)!=a['frameTransform']['sha256'] or sha(comp)!=a['sourceCompositionReceipt']['sha256']:raise ValueError('Current map source evidence hash mismatch')
 nsha=sha(normal_path);out.mkdir(exist_ok=True,parents=True)
 surf=out/'surface.ply';receipt=out/'receipt.json'
 if receipt.is_file() and surf.is_file():
  try:
   r=json.loads(receipt.read_bytes())
   if r.get('mapContentSha256')==a['mapContentSha256'] and r.get('sourceCandidateReceiptSha256')==a['sourceCompositionReceipt']['sha256'] and r.get('sourceCandidateMeshSha256')==meshref['sha256'] and r.get('normalDisplaySha256')==nsha and r['surface']['sha256']==sha(surf):
    return {'phase':'current-station-preview-unchanged','receipt':str(receipt),'mapContentSha256':a['mapContentSha256'],'surfaceSha256':r['surface']['sha256']}
  except (OSError,ValueError,KeyError):pass
 matrix=np.asarray(json.loads(tf.read_bytes())['matrix_column_vector'])
 if matrix.shape!=(4,4) or not np.isfinite(matrix).all():raise ValueError('Invalid accepted map transform')
 mesh=trimesh.load(meshpath,force='mesh',process=False); V=np.asarray(mesh.vertices);display=V@matrix[:3,:3].T+matrix[:3,3]
 with tempfile.TemporaryDirectory(prefix='.station-projection-',dir=out) as tmp:
  d=pathlib.Path(tmp);artifact=export_display(mesh,display,json.loads(normal_path.read_bytes()),d/'surface.ply')
  r={'schema':1,'kind':'station-current-surface-preview','isAuthoritative':False,'coordinateFrame':'normal Gaussian local coordinates via accepted native-to-Station transform','mapContentSha256':a['mapContentSha256'],'sourceCandidateReceiptSha256':a['sourceCompositionReceipt']['sha256'],'sourceCandidateMeshSha256':meshref['sha256'],'candidateFrameSha256':a['mapFrameSha256'],'frameTransformSha256':a['frameTransform']['sha256'],'normalDisplaySha256':nsha,'surface':artifact,'mapModified':False}
  (d/'receipt.json').write_text(json.dumps(r,indent=2)+'\n')
  if sha(pointer)!=before:raise ValueError('Accepted current map changed during projection')
  os.replace(d/'surface.ply',surf);os.replace(d/'receipt.json',receipt)
 return {'phase':'current-station-preview-updated','receipt':str(receipt),'mapContentSha256':a['mapContentSha256'],'surfaceSha256':artifact['sha256']}
def main():
 if '--publish-current' in __import__('sys').argv:
  p=argparse.ArgumentParser();p.add_argument('--publish-current',type=pathlib.Path,required=True);p.add_argument('--normal-display',type=pathlib.Path,required=True);p.add_argument('--out',type=pathlib.Path,required=True);x=p.parse_args();print(json.dumps(publish_current(x.publish_current,x.normal_display,x.out)));return
 a=argparse.ArgumentParser();a.add_argument('--candidate-receipt',type=pathlib.Path,required=True);a.add_argument('--alignment',type=pathlib.Path,required=True);a.add_argument('--reference-display',type=pathlib.Path,required=True);a.add_argument('--normal-display',type=pathlib.Path,required=True);a.add_argument('--comparison-receipt',type=pathlib.Path,required=True);a.add_argument('--out',type=pathlib.Path,required=True);v=a.parse_args()
 rec=json.loads(v.candidate_receipt.read_text());assert rec['isAuthoritative'] is False
 composed=rec.get('kind')=='native-khronos-current-historical-composition-candidate'
 frame=rec['identity']['candidateFrameSha256'] if composed else rec['evidence']['candidateFrameSha256']
 name='composed-native-candidate.ply' if composed else 'mesh.ply'
 artifact=next(x for x in rec['artifacts'] if x['name']==name);p=v.candidate_receipt.parent/artifact['name'];assert sha(p)==artifact['sha256'] and p.stat().st_size==artifact['bytes']
 comp=json.loads(v.comparison_receipt.read_text());assert comp['candidateMeshSha256']==artifact['sha256'] and comp['candidateReceiptSha256']==sha(v.candidate_receipt) and comp['candidateFrameSha256']==frame
 m=trimesh.load(p,force='mesh',process=False);v.out.mkdir(exist_ok=False,parents=True)
 r=export(m,*(json.loads(x.read_text()) for x in (v.alignment,v.reference_display,v.normal_display)),v.out/'surface.ply')
 result={'schema':1,'kind':'station-current-surface-preview','isAuthoritative':False,'coordinateFrame':'normal Gaussian local coordinates transformed through exact incumbent Station frame','sourceCandidateReceiptSha256':sha(v.candidate_receipt),'sourceCandidateMeshSha256':sha(p),'comparisonReceiptSha256':sha(v.comparison_receipt),'alignmentSha256':sha(v.alignment),'referenceDisplaySha256':sha(v.reference_display),'normalDisplaySha256':sha(v.normal_display),'candidateFrameSha256':frame,'surface':r,'mapModified':False,'scope':'Optional independently compared native measured surface preview; composed candidate contains retained historical geometry. No topology edits, no live publication.'}
 (v.out/'receipt.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':main()

