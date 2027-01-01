"""Aggregate camera RGB evidence inside an explicitly selected crop. No image retention."""
import math


def _hue(x,y,mass):
    """Angle of the chroma-weighted circular resultant; zero degrees is red."""
    length=math.hypot(x,y)
    if not mass:return {'degrees':None,'concentration':None}
    return {'degrees':round(math.degrees(math.atan2(y,x))%360,2)%360 if length else None,
            'concentration':round(min(1.,length/mass),5)}


def appearance(rgb):
    """Measure the decoded parent crop before its existing JPEG re-encoding."""
    import numpy as np
    a=np.asarray(rgb)
    if a.ndim!=3 or a.shape[2]!=3 or a.dtype!=np.uint8 or not a.size:
        raise ValueError('RGB8 region required')
    n=a.shape[0]*a.shape[1]
    value=np.maximum(np.maximum(a[:,:,0],a[:,:,1]),a[:,:,2])
    hist=np.bincount(value.ravel(),minlength=256).cumsum()
    quantiles=[int(hist.searchsorted((p*n+99)//100)) for p in (10,50,90,99)]
    totals=[0,0,0];chroma=bright=bx=by=weight=0.
    # Bounded scratch strips; all pixels contribute. The opponent axes are
    # orthogonal in the plane normal to the equal-RGB axis, up to common scale.
    for off in range(0,a.shape[0],32):
        block=a[off:off+32]
        for i in range(3):totals[i]+=int(block[:,:,i].sum(dtype=np.int64))
        r,g,b=np.moveaxis(block.astype(np.float64),2,0)
        x=r-.5*(g+b);y=(g-b)*(math.sqrt(3)/2)
        strength=np.hypot(x,y)
        z=np.maximum(0,value[off:off+32].astype(np.float64)-quantiles[1])
        chroma+=float(strength.sum())
        weight+=float(z.sum())
        bright+=float((strength*z).sum())
        bx+=float((x*z).sum());by+=float((y*z).sum())
    r,g,b=totals
    return {'schema':1,'pixels':n,'rgbMean8':[round(v/n,3) for v in totals],
            'maxChannel8':dict(zip(('p10','p50','p90','p99'),quantiles)),
            'meanChroma8':round(chroma/n,4),
            'hue':_hue(r-.5*(g+b),(g-b)*(math.sqrt(3)/2),chroma),
            'aboveMedianHue':_hue(bx,by,bright),
            'aboveMedianChroma8':round(bright/weight,4) if weight else None,
            'basis':'Whole selected region, decoded camera RGB before crop compression. Opponent hue in degrees, red 0, green 120, blue 240. Low chroma or concentration weakens a hue summary. Highlights weight excess over median max channel. No object isolation, physical luminance or power measurement.'}
