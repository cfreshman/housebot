"""Use the existing held-out SIFT / PnP camera fit against the selected COLMAP frame."""
import sys,json,hashlib
from pathlib import Path
from localize import Map
from localize_scan import fit
from prepare import sha

root=Path(sys.argv[1])
candidate=json.loads((root/'process.json').read_text())['model']
model=Map(root/'sfm',candidate['id'])
assert sha(model.model/'images.txt')==candidate['frameId']
assert sha(model.model/'points3D.txt')==candidate['pointsHash']
model.index()
image=Path(sys.argv[2])
result=fit(model,image)
out={'frameId':candidate['frameId'],'pointsHash':candidate['pointsHash'],'imageHash':sha(image),
     'units':'unscaled map coordinates','metricVerified':False,'position':None,'accepted':False}
if result:
    out.update({k:result[k] for k in ('matches','trainingInliers','testInliers','testCount','heldoutRegions',
                 'allTestMedianPx','accepted','conditionalScatter90')})
    if result['accepted']:
        out.update(position=result['xyz'],rotation=result['rotation'])
print(json.dumps(out,allow_nan=False))
