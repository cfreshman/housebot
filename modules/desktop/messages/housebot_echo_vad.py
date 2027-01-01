def residual_dominated(pink, far_frames, threshold=.65):
    """Only gate VAD onset on existing aligned playback-reference coherence.
    Never modify the pink samples passed to the existing decoder.
    """
    import numpy as np
    x=np.asarray(pink,dtype=np.float64);x=x-x.mean();xx=float(np.dot(x,x))
    if xx<=1:return False
    for far in far_frames:
        f=np.asarray(far,dtype=np.float64)
        if f.shape!=x.shape:continue
        f=f-f.mean();ff=float(np.dot(f,f))
        if ff>1 and abs(float(np.dot(x,f)))/(xx*ff)**.5>=threshold:return True
    return False