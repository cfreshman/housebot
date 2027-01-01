from localize import *
P=Path(__file__).resolve().parent
def run(root):
 cv2.setRNGSeed(501);m=Map(root);ids=sorted(m.images,key=lambda i:m.images[i]['name']);hold=ids[4::10]
 frames=P/'original'
 selected=json.loads((frames/'selection.json').read_bytes())['keyframes']
 # Exclude database images in the decoded time range (two source samples per second).
 withheld=set(hold)|{i for i in ids if 16<=int(m.images[i]['name'][6:11])<=29}
 m.index(withheld);K,dist,shape=m.lens(ids[0])
 def observe(path):
   im=cv2.imread(str(path),cv2.IMREAD_GRAYSCALE)
   assert im is not None and abs(im.shape[1]/im.shape[0]-shape[0]/shape[1])<.01
   g=cv2.resize(im,tuple(map(int,shape)),interpolation=cv2.INTER_AREA)
   kp,d=cv2.SIFT_create(nfeatures=3500,contrastThreshold=.02).detectAndCompute(g,None)
   if d is None:return None
   return m.solve(np.array([k.pt for k in kp]),d,K,dist,shape)
 validation=[]
 for i in hold[1::4]:
   ref=m.images[i];v=observe(m.root.parent/'frames'/ref['name'])
   if v:
      v.update(error=float(np.linalg.norm(v['xyz']-ref['C'])),angularDeg=float(np.rad2deg(Rotation.from_matrix(np.array(v['rotation'])@ref['R'].T).magnitude())))
   print('reextract',ref['name'],None if not v else (v['accepted'],v['testInliers'],v['error']),flush=True)
   validation.append(dict(name=ref['name'],result=v))
 seq=[]
 for sample in selected:
    z=observe(frames/sample['path'])
    print('sample',round(sample['videoSeconds'],3),None if not z else (z['accepted'],z['testInliers'],round(z['allTestMedianPx'],2)),flush=True)
    seq.append(dict(pts=sample['pts'],t=sample['videoSeconds'],pose=z))
 result=dict(removed=len(withheld),source='original phone video',independentMap=False,knownLens=True,validation=validation,track=seq)
 (P/'phone-check.json').write_text(json.dumps(result,indent=2))
if __name__=='__main__':run(sys.argv[1])

