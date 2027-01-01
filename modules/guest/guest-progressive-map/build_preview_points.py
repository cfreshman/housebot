"""Offline immutable XYZRGBA point preview from exact binary Gaussian PLY.
No source mutation, no network. Run only against authorized measured source.
"""
import argparse,hashlib,json,pathlib,math,numpy as np
TYPES={'float':'<f4','float32':'<f4','double':'<f8','float64':'<f8','uchar':'u1','uint8':'u1','char':'i1','int8':'i1','short':'<i2','ushort':'<u2','int':'<i4','uint':'<u4'}
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def parse(p):
 props=[];n=None;in_vertex=False;fmt=False
 with open(p,'rb') as f:
  for _ in range(4096):
   line=f.readline(8192).decode('ascii','strict').strip();w=line.split()
   if line=='format binary_little_endian 1.0':fmt=True
   if w[:1]==['element']:
    in_vertex=w[1]=='vertex'
    if in_vertex:n=int(w[2])
   if in_vertex and w[:1]==['property']:
    if len(w)!=3 or w[1] not in TYPES:raise ValueError('unsupported vertex property')
    props.append((w[2],TYPES[w[1]]))
   if line=='end_header':offset=f.tell();break
  else:raise ValueError('missing header')
 if not fmt or not n or n>10000000:raise ValueError('unsupported PLY')
 dtype=np.dtype(props)
 if not all(k in dtype.names for k in ('x','y','z')):raise ValueError('missing XYZ')
 return np.memmap(p,mode='r',dtype=dtype,offset=offset,shape=(n,))
def matrix(doc):
 if 'threejs_column_major_elements' in doc:
  a=np.asarray(doc['threejs_column_major_elements'],float).reshape(4,4,order='F')
 else:
  basis=np.asarray(doc['basis'],float);center=np.asarray(doc['center'],float);a=np.eye(4);a[:3,:3]=basis.T;a[:3,3]=-basis.T@center
 if not np.isfinite(a).all() or not np.allclose(a[3],[0,0,0,1],atol=1e-6):raise ValueError('invalid transform')
 q=a[:3,:3];s=np.linalg.norm(q[:,0])
 if s<=0 or not np.allclose(q.T@q,np.eye(3)*s*s,rtol=1e-5,atol=1e-7) or np.linalg.det(q)<=0:raise ValueError('not proper uniform similarity')
 return a
def order_points(x,limit):
 lo=x.min(0);span=np.maximum(x.max(0)-lo,1e-9);chosen=[];seen=np.zeros(len(x),bool)
 for grid in (12,24,48):
  v=np.clip(((x-lo)/span*grid).astype(np.int64),0,grid-1);k=v[:,0]+grid*(v[:,1]+grid*v[:,2]);idx=np.flatnonzero(~seen)
  # Deterministic scrambled cell order covers room, not acquisition order.
  h=((k[idx]*2654435761)&0xffffffff);o=idx[np.argsort(h,kind='stable')];keys=k[o];first=np.r_[True,keys[1:]!=keys[:-1]];pick=o[first];take=pick[:max(0,limit-len(chosen))];chosen.extend(take.tolist());seen[take]=True
  if len(chosen)>=limit:return np.asarray(chosen,np.int64)
 if len(chosen)<limit:
  rest=np.flatnonzero(~seen);rng=np.random.default_rng(731);rng.shuffle(rest);chosen.extend(rest[:limit-len(chosen)].tolist())
 return np.asarray(chosen,np.int64)
def build(source,transform,out,limit=65536):
 a=parse(source);m=matrix(json.loads(pathlib.Path(transform).read_text(encoding='utf-8-sig')))
 xyz=np.column_stack([a[k] for k in ('x','y','z')]).astype(np.float64)@m[:3,:3].T+m[:3,3]
 ok=np.isfinite(xyz).all(1);idx=np.flatnonzero(ok)
 if not len(idx):raise ValueError('no finite points')
 select=idx[order_points(xyz[idx],min(limit,len(idx)))];names=a.dtype.names
 if all(k in names for k in ('red','green','blue')):rgb=np.column_stack([a[k][select] for k in ('red','green','blue')])
 elif all(k in names for k in ('f_dc_0','f_dc_1','f_dc_2')):rgb=(.5+.28209479177387814*np.column_stack([a[k][select] for k in ('f_dc_0','f_dc_1','f_dc_2')]))*255
 else:raise ValueError('no actual color fields')
 alpha=np.full(len(select),255)
 if 'opacity' in names:alpha=255/(1+np.exp(-np.clip(a['opacity'][select],-30,30)))
 if not np.isfinite(rgb).all() or not np.isfinite(alpha).all():raise ValueError('invalid colors')
 outdtype=np.dtype([('xyz','<f4',(3,)),('rgba','u1',(4,))]);data=np.empty(len(select),outdtype);data['xyz']=xyz[select];data['rgba'][:,:3]=np.clip(np.rint(rgb),0,255);data['rgba'][:,3]=np.clip(np.rint(alpha),0,255)
 out=pathlib.Path(out);out.mkdir(parents=True,exist_ok=True);raw=data.tobytes();digest=hashlib.sha256(raw).hexdigest();file=out/('preview-'+digest+'.bin')
 if file.exists() and sha(file)!=digest:raise ValueError('immutable preview collision')
 if not file.exists():
  with file.open('xb')as f:f.write(raw)
 meta={'schema':1,'format':'station-display-f32-rgba8-v1','coordinateFrame':'station-display','recordBytes':16,'pointCount':len(select),'chunkBytes':65536,'size':len(raw),'file':file.name,'sha256':digest,'sourceSha256':sha(source),'transformSha256':sha(transform)}
 path=out/'preview-point-manifest.json';tmp=out/'preview-point-manifest.new';tmp.write_text(json.dumps(meta,indent=2));tmp.replace(path);return meta
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--source',type=pathlib.Path,required=True);p.add_argument('--transform',type=pathlib.Path,required=True);p.add_argument('--out',type=pathlib.Path,required=True);p.add_argument('--limit',type=int,default=65536);x=p.parse_args()
 if not 1<=x.limit<=65536:raise ValueError('point budget')
 print(json.dumps(build(x.source,x.transform,x.out,x.limit)))

