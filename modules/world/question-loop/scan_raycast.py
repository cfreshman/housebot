"""First surface raycast on the configured historic scanned 3D room mesh. No inference or media."""
import hashlib,json,math
from pathlib import Path
import numpy as np
from spatial_query import map_transform,view,rays
from spatial_ray_search import decision_ray,make_ray
from world_region import sha

def load_mesh(path,expected):
    p=Path(path)
    if sha(p)!=expected:raise ValueError('configured scan mesh changed')
    with p.open('rb') as f:
        header=[]
        for _ in range(64):
            line=f.readline().decode('ascii').strip();header.append(line)
            if line=='end_header':break
        if header[:2]!=['ply','format binary_little_endian 1.0'] or header[-1]!='end_header':raise ValueError('unsupported scan mesh format')
        nv=int(next(x.split()[-1] for x in header if x.startswith('element vertex '))); nf=int(next(x.split()[-1] for x in header if x.startswith('element face ')))
        expected_header=['ply','format binary_little_endian 1.0',f'element vertex {nv}','property float x','property float y','property float z','property uchar red','property uchar green','property uchar blue',f'element face {nf}','property list uchar int vertex_indices','end_header']
        if header!=expected_header or nv<=0 or nf<=0:raise ValueError('unsupported scan geometry layout')
        v=np.fromfile(f,dtype=[(k,'<f4') for k in 'xyz']+[(k,'u1') for k in ('red','green','blue')],count=nv)
        faces=np.fromfile(f,dtype=[('n','u1'),('indices','<i4',(3,))],count=nf)
        if len(v)!=nv or len(faces)!=nf or np.any(faces['n']!=3) or np.any(faces['indices']<0) or np.any(faces['indices']>=nv):raise ValueError('invalid scan triangles')
        if f.read(1):raise ValueError('unexpected scan mesh data')
    xyz=np.column_stack([v[k] for k in 'xyz'])
    if not np.isfinite(xyz).all():raise ValueError('invalid scan vertices')
    return xyz,faces['indices']

def nearest_hit(vertices,faces,origin,direction,*,crossings=None,offset=0):
    # Two-sided Moller-Trumbore: vertex winding in the measured open mesh is arbitrary.
    v0=vertices[faces[:,0]]; a=vertices[faces[:,1]]-v0; b=vertices[faces[:,2]]-v0
    d=np.asarray(direction,dtype=float); o=np.asarray(origin,dtype=float)
    h=np.cross(d,b);det=np.einsum('ij,ij->i',a,h);valid=np.abs(det)>1e-8
    inv=np.divide(1.,det,out=np.zeros_like(det),where=valid)
    s=o-v0;u=inv*np.einsum('ij,ij->i',s,h);q=np.cross(s,a)
    v=inv*(q@d);t=inv*np.einsum('ij,ij->i',b,q)
    valid&=(u>=0)&(v>=0)&(u+v<=1)&(t>1e-5)&np.isfinite(t)
    if not np.any(valid):return None
    if crossings is not None:
        for j in np.flatnonzero(valid):
            crossings.append((float(t[j]),offset+int(j),
                              [float(1-u[j]-v[j]),float(u[j]),float(v[j])]))
    i=int(np.argmin(np.where(valid,t,np.inf)));return float(t[i]),i

def scan_frame(state,mesh,th):
    """Use the same column-vector similarity as the viewer for this exact mesh."""
    h=mesh['sha256']
    if len(h)!=64 or any(c not in '0123456789abcdef' for c in h):raise ValueError('invalid scan asset digest')
    binding=Path(__file__).with_name('scan-frames')/(h+'.json')
    if not binding.is_file():raise ValueError('scan has no registered mesh-to-Station transform')
    config=json.loads(binding.read_text(encoding='utf-8-sig'))
    if (config['meshSha256']!=h or config['mapTransformSha256']!=th
            or mesh.get('mapTransformSha256')!=th):raise ValueError('scan binding revision changed')
    raw=(Path(state)/config['meshToStation']).read_bytes()
    frame_hash=hashlib.sha256(raw).hexdigest()
    if frame_hash!=config['meshToStationSha256']:raise ValueError('scan transform revision changed')
    t=json.loads(raw.decode('utf-8-sig'))
    matrix=np.asarray(t['threejs_column_major_elements'],float).reshape(4,4,order='F')
    A=matrix[:3,:3];s2=float(A[0]@A[0])
    if not (np.isfinite(matrix).all() and np.allclose(matrix[3],[0.,0.,0.,1.],rtol=0,atol=1e-6)
            and s2>0 and np.linalg.det(A)>0 and np.allclose(A@A.T,s2*np.eye(3),rtol=1e-5,atol=1e-5*s2)):
        raise ValueError('invalid scan similarity')
    return matrix,frame_hash

def intersect_saved_ray(state,mesh,ray,tr,th):
    """Intersect in Station units, including the mesh scale. No capture or model call."""
    if ray.get('mapTransformSha256')!=th:raise ValueError('ray and map revisions differ')
    frame,frame_hash=scan_frame(state,mesh,th)
    C=np.asarray(ray['originXYZ'],float);D=np.asarray(ray['centerDirectionXYZ'],float)
    if C.shape!=(3,) or D.shape!=(3,) or not np.isfinite([C,D]).all() or not np.linalg.norm(D)>0:
        raise ValueError('invalid camera ray')
    D=D/np.linalg.norm(D)
    vertices,faces=load_mesh(mesh['path'],mesh['sha256'])
    # Row-vector vertices, column-vector viewer transform. Never apply the reference basis twice.
    station=vertices.astype(float)@frame[:3,:3].T+frame[:3,3]
    hit=None;crossings=[]
    for start in range(0,len(faces),32768):
        local=nearest_hit(station,faces[start:start+32768],C,D,crossings=crossings,offset=start)
        if local and (hit is None or local[0]<hit[0]):hit=(local[0],start+local[1])
    weights=None;point=None
    if hit:
        a,b,c=station[faces[hit[1]]]
        # Refine on the selected triangle using the original double-precision Station ray.
        distance,u,v=np.linalg.solve(np.column_stack((D,a-b,a-c)),a-C)
        weights=[float(1-u-v),float(u),float(v)]
        if distance<=0 or min(weights)<-1e-5:raise ValueError('unstable scan intersection')
        point=(C+distance*D).tolist()
        hit=(float(distance),hit[1])
    if hit:
        # Keep the existing first hit, including its exact refined depth and weights.
        crossings.sort(key=lambda x:(x[0],x[1]))
        if crossings[0][1]!=hit[1]:raise ValueError('first crossing inconsistent')
        crossings[0]=(hit[0],hit[1],weights)
        from scan_support import summarize
        support=summarize(state,mesh,th,frame_hash,frame,station,faces,C,D,crossings)
    else:
        from scan_support import summarize_miss
        support=summarize_miss(state,mesh,th,frame_hash,C,D)
    if sha(Path(state)/'calibration/reference-display-transform.json')!=th:raise ValueError('map revision changed')
    return {'schema':1,'operation':'raycast_scan','coordinateFrame':'station-display','units':tr['units'],
            'mapTransformSha256':th,'scanMeshSha256':mesh['sha256'],'meshToStationSha256':frame_hash,
            'scanMeshTriangles':len(faces),'rayEvidence':ray,'status':'hit' if hit else 'no_hit',
            'point':point,'rayDistance':hit[0] if hit else None,'triangleIndex':hit[1] if hit else None,
            'triangleWeights':weights,'scanSupport':support,
            'description':'First historical scan surface along the image ray. Current object depth, visibility and identity remain unknown. A miss can be a scan hole. Distances use the display map units.'}


def cast(state,args,allowed,dbs,mesh,*,localization=None):
    tr,_,th=map_transform(state)
    if not isinstance(mesh,dict) or mesh.get('mapTransformSha256')!=th or mesh.get('coordinateFrame')!='colmap-world':raise ValueError('no scanned mesh configured for current map revision')
    source=args.get('source');eid=args.get('decisionEvidenceId');region=args.get('region');uv=args.get('uv')
    if eid:
        if region is not None or uv is not None:raise ValueError('exact decision supplies crop/box center')
        ray=decision_ray(state,eid,source,allowed,dbs,localization=localization)
    elif region is not None:
        if source not in allowed or uv is not None:raise ValueError('choose one authorized image source and region')
        ray=make_ray(state,source,region)
    elif uv is not None:
        if source not in allowed:raise ValueError('unauthorized source')
        uv=np.asarray(uv,float)
        if uv.shape!=(2,) or not np.isfinite(uv).all() or np.any(uv<0) or np.any(uv>1):raise ValueError('normalized image point required')
        _,_,basis,actual,reg,camera=view(state,source)
        if actual!=th:raise ValueError('map revision changed')
        d,ok=rays([uv],reg,basis)
        if not bool(ok[0]):raise ValueError('image point outside calibrated image')
        ray={'source':source,'region':None,'uv':uv.tolist(),'originXYZ':reg['position_display'],'centerDirectionXYZ':d[0].tolist(),'camera':camera,'mapTransformSha256':th}
    else:raise ValueError('provide decisionEvidenceId or source and uv/region')
    return intersect_saved_ray(state,mesh,ray,tr,th)

