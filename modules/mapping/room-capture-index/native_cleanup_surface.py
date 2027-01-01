"""Native Open3D exact duplicate removal and connected component preview candidate.
The original native surface remains immutable; this optional cleanup is compared
on the same independent heldouts before visual review."""
import argparse,json,pathlib,time
import numpy as np
from native_compare_current_surface import load_native,mesh_artifact,sha
def main():
 a=argparse.ArgumentParser();a.add_argument('--source',type=pathlib.Path,required=True);a.add_argument('--open3d-package',type=pathlib.Path,required=True);a.add_argument('--out',type=pathlib.Path,required=True);v=a.parse_args()
 t=time.perf_counter();o,dlls=load_native(v.open3d_package);r,raw,m=mesh_artifact(o,v.source)
 before={'vertices':len(m.vertices),'triangles':len(m.triangles)}
 m.remove_duplicated_vertices();m.remove_duplicated_triangles();m.remove_degenerate_triangles();m.remove_unreferenced_vertices()
 labels,counts,areas=m.cluster_connected_triangles();counts=np.asarray(counts);areas=np.asarray(areas);labels=np.asarray(labels)
 if not len(counts):raise ValueError('No connected surface')
 best=int(np.argmax(counts));m.remove_triangles_by_mask((labels!=best).tolist());m.remove_unreferenced_vertices()
 v.out.mkdir(exist_ok=False,parents=True);dst=v.out/'mesh.ply'
 if not o.io.write_triangle_mesh(str(dst),m,write_ascii=False,write_vertex_normals=False,write_vertex_colors=True):raise ValueError('Native PLY write failed')
 check=o.io.read_triangle_mesh(str(dst));assert len(check.vertices)==len(m.vertices) and len(check.triangles)==len(m.triangles)
 result={**r,'kind':'native-open3d-connected-component-preview','sourceCandidateReceiptSha256':sha(v.source),'sourceCandidateMeshSha256':raw['sha256'],'nativeCleanup':{'open3dVersion':'0.20.0','operations':['remove_duplicated_vertices','remove_duplicated_triangles','remove_degenerate_triangles','cluster_connected_triangles','largest_triangle_count_component','remove_unreferenced_vertices'],'before':before,'after':{'vertices':len(m.vertices),'triangles':len(m.triangles)},'componentCount':len(counts),'largestCounts':sorted(map(int,counts),reverse=True)[:12],'retainedTriangleFraction':len(m.triangles)/before['triangles'],'elapsedSeconds':time.perf_counter()-t},'artifacts':[{'name':'mesh.ply','bytes':dst.stat().st_size,'sha256':sha(dst)}],'mapModified':False,'isAuthoritative':False}
 (v.out/'receipt.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result['nativeCleanup'],indent=2));print(result['artifacts'])
if __name__=='__main__':main()
