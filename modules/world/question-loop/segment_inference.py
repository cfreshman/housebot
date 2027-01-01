"""On-demand, source-raster instance masks. All inference is local CPU ONNX.

A label is a proposed detector class, never an entity match. The caller owns
source metadata, parent-frame/crop lineage and acquisition/derivation times.
"""
from __future__ import annotations
import ast
from functools import lru_cache
import hashlib
from pathlib import Path
import sys

MODEL_ID = 'unileon-robotics/YOLO11-ONNX'
MODEL_REVISION = '0e2a3f195ae62a25bc038ee9665b8e4ac5b98793'
MODEL_FILE = 'yolo11n-seg.onnx'
MODEL_SHA256 = 'f2616a376c3999dfecad4e1e4488c7a2729edf1c74081e74fdc9bdff4a1d6547'
MODEL_BYTES = 11721598
BACKEND = 'CPUExecutionProvider'
MIN_SCORE = .25
NMS_IOU = .65
HEIGHT, WIDTH = 480, 640
N_CLASSES = 80
N_MASKS = 32

def _path(state):
    state = Path(state)
    paths = (Path(__file__).resolve().with_name(MODEL_FILE),
             state/'models'/MODEL_FILE,
             Path('D:/HousebotModels/housebot-segmentation')/MODEL_FILE)
    for path in paths:
        if path.is_file():
            return path
    raise FileNotFoundError('Missing pinned yolo11n-seg.onnx beside segment_inference.py or under state/models')

def _runtime():
    try:
        import onnxruntime as ort
    except ModuleNotFoundError as exc:
        if exc.name != 'onnxruntime':
            raise
        # Existing isolated Windows CPU distribution used by the pose benchmark.
        path = str(Path('D:/HousebotModels/pose-benchmark/runtime'))
        if path not in sys.path:
            sys.path.append(path)
        import onnxruntime as ort
    return ort

@lru_cache(maxsize=1)
def _session(path):
    if path.stat().st_size != MODEL_BYTES:
        raise ValueError('Segmentation model length mismatch')
    with path.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != MODEL_SHA256:
            raise ValueError('Segmentation model SHA-256 mismatch')
    ort = _runtime()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    opts.enable_cpu_mem_arena = False
    opts.add_session_config_entry('session.intra_op.allow_spinning', '0')
    session = ort.InferenceSession(str(path), sess_options=opts, providers=[BACKEND])
    if session.get_providers() != [BACKEND]:
        raise RuntimeError('Unexpected segmentation backend')
    names = ast.literal_eval(session.get_modelmeta().custom_metadata_map.get('names','{}'))
    return session, names

def _nms(np, boxes, scores, labels):
    """Stable class-aware suppression on source-raster pixel coordinates."""
    alive = np.argsort(-scores,kind='stable')
    area = (boxes[:,2]-boxes[:,0])*(boxes[:,3]-boxes[:,1])
    while alive.size:
        ix, rest = alive[0], alive[1:]
        yield ix
        overlap = np.maximum(0,np.minimum(boxes[ix,2:],boxes[rest,2:])
                             -np.maximum(boxes[ix,:2],boxes[rest,:2]))
        shared = overlap[:,0]*overlap[:,1]
        union = area[ix]+area[rest]-shared
        alive = rest[(labels[ix]!=labels[rest]) | (shared<=NMS_IOU*union)]

def segment(image_bytes, *, state):
    """Yield label, proposed class confidence, and a source-height × width boolean mask."""
    import cv2
    import numpy as np
    image=cv2.imdecode(np.frombuffer(image_bytes,dtype=np.uint8),
                       cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    if image is None:
        raise ValueError('Undecodable source image')
    h,w=image.shape[:2]
    scale=min(WIDTH/w,HEIGHT/h)
    sw,sh=max(1,round(w*scale)),max(1,round(h*scale))
    dx,dy=(WIDTH-sw)//2,(HEIGHT-sh)//2
    canvas=np.full((HEIGHT,WIDTH,3),114,dtype=np.uint8)
    canvas[dy:dy+sh,dx:dx+sw]=cv2.resize(image,(sw,sh),interpolation=cv2.INTER_LINEAR)
    tensor=np.ascontiguousarray(canvas[:,:,::-1].transpose(2,0,1)[None],dtype=np.float32)
    tensor/=255.
    session,names=_session(_path(state))
    predictions,proto=session.run(['output0','output1'],{'images':tensor})
    if predictions.shape!=(1,4+N_CLASSES+N_MASKS,6300) or proto.shape!=(1,N_MASKS,120,160):
        raise ValueError('Unexpected segmentation output schema')
    pred=predictions[0].T
    probs=pred[:,4:4+N_CLASSES]
    labels=probs.argmax(axis=1)
    scores=probs[np.arange(len(pred)),labels]
    keep=(scores>=MIN_SCORE)&(scores<=1)&np.isfinite(pred).all(axis=1)
    pred,scores,labels=pred[keep],scores[keep],labels[keep]
    if not len(pred):
        return
    mid,half=pred[:,:2],pred[:,2:4]/2
    boxes=np.concatenate((mid-half,mid+half),axis=1)
    boxes[:,0::2]=np.clip((boxes[:,0::2]-dx)*(w/sw),0,w)
    boxes[:,1::2]=np.clip((boxes[:,1::2]-dy)*(h/sh),0,h)
    ok=(boxes[:,2]>boxes[:,0])&(boxes[:,3]>boxes[:,1])
    pred,scores,labels,boxes=pred[ok],scores[ok],labels[ok],boxes[ok]
    # Inverse map: source pixel centres -> letterboxed input -> prototype grid.
    # Rasterize only the box to bound scratch space. Never resize the output mask.
    sx,sy=(sw/w)/4,(sh/h)/4
    for ix in _nms(np,boxes,scores,labels):
        x0,y0,x1,y1=np.ceil(boxes[ix]-.5).astype(int)
        if x1<=x0 or y1<=y0:
            continue
        logits=np.einsum('c,cyx->yx',pred[ix,-N_MASKS:],proto[0])
        inverse=np.array([[sx,0,dx/4+sx*(x0+.5)-.5],
                          [0,sy,dy/4+sy*(y0+.5)-.5]],dtype=np.float64)
        region=cv2.warpAffine(logits,inverse,(int(x1-x0),int(y1-y0)),
            flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REPLICATE)>0
        if not region.any():
            continue
        mask=np.zeros((h,w),dtype=np.bool_)
        mask[y0:y1,x0:x1]=region
        label=names.get(int(labels[ix]),'unknown')
        yield {'label':label,'confidence':float(scores[ix]),'mask':mask}
