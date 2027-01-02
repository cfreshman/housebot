"""Official EfficientTAM adapter; one local, finite selected image sequence.

The caller owns clip/source-time scope. Images never leave the process's local
host. No object IDs outside this request, no 3D or physical identity claims.
"""
from pathlib import Path
import hashlib, io, tempfile, time
import numpy as np
from PIL import Image

MODEL='EfficientTAM-ti-512x512'
REVISION='abcd061ebd3cc6e7527d152d75b890126aaa53f6'
CONFIG='configs/efficienttam/efficienttam_ti_512x512.yaml'

def validate(frames, seed):
    if len(frames)<2: raise ValueError('at least two retained source exposures required')
    old=None; size=None
    for f in frames:
        raw=f['jpeg']
        if hashlib.sha256(raw).hexdigest()!=f['sha256']: raise ValueError('exact source image digest mismatch')
        with Image.open(io.BytesIO(raw)) as p:
            if p.format!='JPEG': raise ValueError('official video predictor expects original JPEG images')
            if size is None: size=p.size
            if p.size!=size: raise ValueError('source raster changed')
            p.load()
        key=f['sourceClock']
        if old is not None and (key[:2]!=old[:2] or key[2]<=old[2]): raise ValueError('source clock epoch or sequence changed')
        old=key
    bitmap=np.asarray(seed)
    if bitmap.dtype!=np.bool_ or bitmap.shape!=(size[1],size[0]) or not bitmap.any():
        raise ValueError('nonempty native-raster binary seed required')
    return bitmap

def propagate(frames,seed,*,weights,expected_sha256,device='cpu',threads=2):
    seed=validate(frames,seed)
    weights=Path(weights)
    with weights.open('rb') as f: sha=hashlib.file_digest(f,'sha256').hexdigest()
    if sha!=expected_sha256: raise ValueError('EfficientTAM checkpoint digest mismatch')
    import torch
    from efficient_track_anything.build_efficienttam import build_efficienttam_video_predictor
    torch.set_num_threads(threads)
    t=time.perf_counter()
    model=build_efficienttam_video_predictor(CONFIG,str(weights),device=device,apply_postprocessing=False)
    load_ms=(time.perf_counter()-t)*1000
    rows=[]
    with tempfile.TemporaryDirectory(prefix='housebot-efficienttam-') as d:
        path=Path(d)
        for i,f in enumerate(frames): (path/f'{i:05}.jpg').write_bytes(f['jpeg'])
        s=model.init_state(str(path),offload_video_to_cpu=True,offload_state_to_cpu=True)
        try:
            t=time.perf_counter()
            model.add_new_mask(s,0,1,seed)
            seed_ms=(time.perf_counter()-t)*1000
            t=time.perf_counter()
            for idx,ids,logits in model.propagate_in_video(s):
                ms=(time.perf_counter()-t)*1000;t=time.perf_counter()
                if idx!=len(rows) or list(ids)!=[1]: raise RuntimeError('official predictor frame/object mismatch')
                mask=(logits[0,0]>0).cpu().numpy()
                if mask.shape!=seed.shape: raise RuntimeError('official predictor output raster mismatch')
                rows.append(dict(index=idx,sourceSha256=frames[idx]['sha256'],mask=mask,elapsedMs=ms))
            if len(rows)!=len(frames): raise RuntimeError('incomplete official propagation')
        finally:
            model.reset_state(s)
    return dict(model=MODEL,revision=REVISION,checkpointSha256=sha,device=device,loadMs=load_ms,seedMs=seed_ms,frames=rows)
