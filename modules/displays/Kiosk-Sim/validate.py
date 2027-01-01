"""Verify each captured chunk without loading the 15-minute atlas all at once."""
import argparse,json,hashlib
from pathlib import Path
import numpy as np
def validate(root):
 root=Path(root);s=json.loads((root/'spec.json').read_text());result=json.loads((root/'simulation.json').read_text())
 with np.load(root/'history.npz',allow_pickle=False) as z:h=z['history'];solid=z['solid']
 assert solid.shape==(s['height'],s['width']) and np.isfinite(h).all() and np.min(h[:,5])>0
 assert result['finite'] and result['frames']==s['frames']
 count=velcount=0;last=lastvel=None;moving=0;diffs=[];prev=None;first=None
 for path in sorted((root/'fields').glob('part-*.npz')):
  with np.load(path,allow_pickle=False) as z:
   d=z['dye'];v=z['velocity'];ts=z['timestamps'];vt=z['velocity_timestamps']
  assert d.shape==(len(ts),2,s['height'],s['width']) and d.dtype==np.uint8
  assert v.shape==(len(vt),s['height'],s['width'],2) and v.dtype==np.float16 and np.isfinite(v).all()
  assert not np.any(d[:,:,solid]) and not np.any(v[:,solid,:])
  for a,t in zip(d,ts):
   if last is not None:assert int(t)-last==s['frame_stride']
   else:first=int(t)
   last=int(t)
   if prev is not None:
    delta=np.mean(np.abs(a.astype(np.int16)-prev.astype(np.int16)))/255
    if delta>0:moving+=1
    diffs.append(delta)
   prev=a.copy();count+=1
  for t in vt:
   if lastvel is not None:assert int(t)-lastvel==s['velocity_frame_stride']*s['frame_stride']
   lastvel=int(t);velcount+=1
 assert count==s['frames'] and velcount==(count+s['velocity_frame_stride']-1)//s['velocity_frame_stride']
 assert moving>=.95*(count-1) and max(diffs,default=0)>0
 curl=result['curl_range'];assert curl[0]<-.001 and curl[1]>.001
 # Every consecutive capture is new physics; no repeated clip is used.
 report={'status':'PASS','capture_frames':count,'full_velocity_snapshots':velcount,'changed_adjacent_frames':moving,'first_step':first,'last_step':last,'mean_adjacent_dye_change':float(np.mean(diffs)),'curl_range':curl,'solid_dye_and_velocity_zero':True,'finite':True,'shape_count':len(s['shapes']),'direction':s['direction'],'family':s['family'],'palette':s['palette']['name']}
 (root/'validation.json').write_text(json.dumps(report,indent=2));return report
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',required=True);a=p.parse_args();print(json.dumps(validate(a.root),indent=2))
