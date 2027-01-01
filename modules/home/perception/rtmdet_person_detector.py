"""CPU, person-specific RTMDet Nano ONNX adapter for Housebot evaluation.

Uses official MMDeploy preprocessing from checkpoint pipeline.json.
Returns person proposals; coordinates in RGB input pixel space. The caller owns
tracking, pose validation, screen handling and multi-camera fusion. No media IO.
"""
from pathlib import Path
import sys
import cv2
import numpy as np

class PersonDetector:
    def __init__(self, model_path, runtime_path=None, threads=2):
        if runtime_path:
            sys.path.insert(0,str(Path(runtime_path)))
        import onnxruntime as ort
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=threads
        opts.inter_op_num_threads=1
        opts.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
        opts.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session=ort.InferenceSession(str(model_path),sess_options=opts,providers=['CPUExecutionProvider'])
        self.size=320
        self.mean=np.asarray([103.53,116.28,123.675],np.float32)
        self.std=np.asarray([57.375,57.12,58.395],np.float32)
    def detect(self, image_rgb, low_threshold=.25, high_threshold=.45):
        """Return (strong_proposals, unconfirmed_proposals). Do not treat weak boxes as people until independently supported."""
        h,w=image_rgb.shape[:2]
        scale=self.size/max(w,h)
        nh,nw=max(1,round(h*scale)),max(1,round(w*scale))
        bgr=cv2.cvtColor(image_rgb,cv2.COLOR_RGB2BGR)
        padded=np.full((self.size,self.size,3),114,np.float32)
        padded[:nh,:nw]=cv2.resize(bgr,(nw,nh),interpolation=cv2.INTER_LINEAR)
        inp=np.ascontiguousarray(((padded-self.mean)/self.std).transpose(2,0,1)[None],dtype=np.float32)
        dets,labels=self.session.run(None,{'input':inp})
        strong=[];weak=[]
        for b,l in zip(dets[0],labels[0]):
            score=float(b[4])
            if score<low_threshold:continue
            x0,y0,x1,y1=(b[:4]/scale).tolist()
            box=(max(0.,x0),max(0.,y0),min(float(w),x1),min(float(h),y1))
            if box[0]>=box[2] or box[1]>=box[3]:continue
            (strong if score>=high_threshold else weak).append((box,score))
        return strong,weak



def _area(b):
    return max(0,b[2]-b[0])*max(0,b[3]-b[1])
def _intersection(a,b):
    return max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
def _iou(a,b):
    i=_intersection(a,b)
    return i/max(1.,_area(a)+_area(b)-i)

class PersonTracks:
    """Per-camera independent track proposals. Weak detections cannot start tracks."""
    def __init__(self, pose_ttl=1.5, strong_ttl=8.):
        self.pose_ttl=pose_ttl
        self.strong_ttl=strong_ttl
        self.tracks={}
        self.cache_ids=set()
        self.next_id=1
    def clear(self):
        self.tracks.clear()
        self.cache_ids.clear()
    def _prune(self,now):
        self.tracks={k:t for k,t in self.tracks.items() if now-t['last_pose']<=self.pose_ttl and now-t['last_strong']<=self.strong_ttl}
        self.cache_ids.intersection_update(self.tracks)
    def proposals(self,now,strong=None,weak=None):
        self._prune(now)
        if strong is None:
            return [{'id':i,'box':t['box'],'score':t['score'],'kind':'cached'} for i,t in self.tracks.items() if i in self.cache_ids]
        self.cache_ids.clear()
        taken=set(); out=[]
        def associate(box):
            options=[(_iou(box,t['box']),i) for i,t in self.tracks.items() if i not in taken]
            best=max(options,default=(0,None))
            return best[1] if best[0]>=.20 else None
        for box,score in sorted(strong,key=lambda a:a[1],reverse=True):
            if any(_iou(box,p['box'])>.45 for p in out):continue
            i=associate(box)
            if i is None:
                i=self.next_id;self.next_id+=1
            taken.add(i);out.append({'id':i,'box':box,'score':score,'kind':'strong'})
        for box,score in sorted(weak or [],key=lambda a:a[1],reverse=True):
            if any(_iou(box,p['box'])>.45 for p in out):continue
            i=associate(box)
            if i is None:continue
            taken.add(i);out.append({'id':i,'box':box,'score':score,'kind':'weak_confirmed_track'})
        return out
    def accept_pose(self,proposal,box,now):
        i=proposal['id'];old=self.tracks.get(i)
        if proposal['kind']!='strong' and old is None:return False
        self.tracks[i]={'box':box,'score':proposal['score'],'last_pose':now,'last_strong':now if proposal['kind']=='strong' else old['last_strong']}
        self.cache_ids.add(i)
        return True

