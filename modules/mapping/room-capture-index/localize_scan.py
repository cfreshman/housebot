"""Fit camera centers for uncalibrated video. Rejected fits never receive display coordinates."""
from localize import *
P=Path(__file__).resolve().parent
def fit(m,path):
 im=cv2.imread(str(path),cv2.IMREAD_GRAYSCALE)
 if im is None:return None
 h,w=im.shape;ratio=min(1600/max(h,w),1.)
 size=(round(w*ratio),round(h*ratio))
 small=cv2.resize(im,size,interpolation=cv2.INTER_AREA)
 kp,d=cv2.SIFT_create(nfeatures=3200,contrastThreshold=.02).detectAndCompute(small,None)
 if d is None:return None
 return m.solve(np.array([k.pt for k in kp]),d,None,None,size)
def mapped(result,transform):
 if not result or not result['accepted']:return dict(position=None,quality='rejected',evidence=result)
 B=np.array(transform['basis']);C=np.asarray(transform['center'])
 center=(np.asarray(result['xyz'])-C)@B
 return dict(position=center.tolist(),frame='station-display',quality='provisional',evidence=result)
def run(root,folder,transform,benchmark=False):
 cv2.setRNGSeed(501)
 m=Map(root)
 selection=json.loads((folder/'selection.json').read_bytes())
 source=selection['keyframes'];tr=json.loads(transform.read_bytes())
 if benchmark:
    ids=sorted(m.images,key=lambda i:m.images[i]['name']);hold=ids[4::10]
    m.index(set(hold)|{i for i in ids if 16<=int(m.images[i]['name'][6:11])<=29})
    reference=[]
    for i in hold[1::4]:
        src=m.images[i]
        fit0=fit(m,m.root.parent/'frames'/src['name'])
        if fit0:
            fit0.update(error=float(np.linalg.norm(np.array(fit0['xyz'])-src['C'])),degrees=float(np.rad2deg(Rotation.from_matrix(np.array(fit0['rotation'])@src['R'].T).magnitude())))
        reference.append(fit0)
        print('independent descriptors',src['name'],fit0 and [fit0['accepted'],round(fit0['error'],5),round(fit0['degrees'],3)],flush=True)
    source=source[::2]
 else:m.index();reference=[]
 track=[]
 for record in source:
    path=folder/record['path']
    assert path.resolve().parent==(folder/'frames').resolve() and hashlib.sha256(path.read_bytes()).hexdigest()==record['imageSha']
    z=fit(m,path);row=mapped(z,tr)
    track.append(dict(t=record['videoSeconds'],pts=record['pts'],**row))
    print(round(record['videoSeconds'],3),row['quality'],z and (round(z['focalPx'],1),z['testInliers'],(round(z['allTestMedianPx'],3) if z['allTestMedianPx'] is not None else None)),flush=True)
 out=dict(benchmark=benchmark,mapSha=hashlib.sha256((m.model/'images.txt').read_bytes()).hexdigest(),transformSha=hashlib.sha256(transform.read_bytes()).hexdigest(),
          lensModel='per-frame estimated pinhole + k1; central principal point',unit='unscaled map units',metricVerified=False,reference=reference,track=track)
 (folder/'camera-track.json').write_text(json.dumps(out,indent=2,allow_nan=False))
if __name__=='__main__':
 args=sys.argv[1:];run(Path(args[0]),Path(args[1]),Path(args[2]),'--benchmark' in args)

