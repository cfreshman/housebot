"""Optional numeric comparison of existing registration features. No capture or model."""
import datetime as dt
import json
import math
import os
import time

WIDTH, HEIGHT = 160, 90
COLS, ROWS = 8, 6


def marker(meta, epoch, registration):
    # Never retain the input metadata object. It may contain a thumbnail.
    c = meta.get('captureClock') or {}
    return (meta.get('observedAt'), meta.get('sha256'), c.get('transportEpoch'),
            c.get('decoderEpoch'), c.get('sourcePtsSeconds'), c.get('decodedArrivalMonotonicNs'),
            epoch.get('epoch'), registration)


def _utc_us(s):
    v = dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
    if v.tzinfo is None:
        raise ValueError('missing receiver time offset')
    return round(v.timestamp()*1_000_000)


def _number(v):
    return type(v) in (float,int) and math.isfinite(v)


def timing(a,b):
    start, end = _utc_us(a[0]), _utc_us(b[0])
    transport = bool(a[2] and a[2]==b[2])
    decoder = bool(a[3] and a[3]==b[3])
    same_view = bool(a[6] and a[6]==b[6] and a[7] and a[7]==b[7])
    receiver = (end-start)/1000
    monotonic = (b[5]-a[5])/1e6 if _number(a[5]) and _number(b[5]) else None
    pts = None
    if transport and decoder and _number(a[4]) and _number(b[4]):
        pts = round((b[4]-a[4])*1000,6)
    comparable = (same_view and transport and decoder and pts is not None and pts>0
                  and receiver>0 and (monotonic is None or monotonic>0)
                  and bool(a[1]) and bool(b[1]) and a[1]!=b[1])
    return dict(startReceiverUnixUs=start, endReceiverUnixUs=end, receiverGapMs=receiver,
                monotonicGapMs=monotonic, sourceGapMs=pts,
                receiverMinusSourceMs=round(receiver-pts,6) if pts is not None else None,
                sameTransport=int(transport), sameDecoder=int(decoder),
                sameLensAndRegistration=int(same_view), comparableEndpoints=int(comparable))


def spatial(a,b,H):
    """A and B are the existing ORB luminance planes. H maps previous to current."""
    import cv2
    import numpy as np
    if a.shape!=b.shape or a.ndim!=2:
        return {}
    size=(WIDTH,HEIGHT)
    # Arithmetic remains at low resolution. Read-only with respect to both inputs.
    p=cv2.resize(a,size,interpolation=cv2.INTER_AREA).astype(np.float32)
    q=cv2.resize(b,size,interpolation=cv2.INTER_AREA).astype(np.float32)
    raw=cv2.absdiff(q,p)
    metrics={'rawMae':float(raw.mean())}
    if H is None or H.shape!=(3,3) or not np.isfinite(H).all():
        return metrics
    # Account for pixel centers when conjugating the feature-space homography.
    sx,sy=WIDTH/a.shape[1],HEIGHT/a.shape[0]
    scale=np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1]],dtype=np.float64)
    transform=scale @ H @ np.linalg.inv(scale)
    if not np.isfinite(transform).all() or np.linalg.det(transform)==0:
        return metrics
    def warp(x):
        return cv2.warpPerspective(x,transform,size,flags=cv2.INTER_LINEAR,
                                   borderMode=cv2.BORDER_CONSTANT,borderValue=0)
    valid=warp(np.ones_like(p))==1
    n=int(valid.sum())
    metrics['validOverlapFraction']=n/valid.size
    if not n:
        return metrics
    aligned=warp(p)
    metrics.update(rawOverlapMae=float(raw[valid].mean()),
                   alignedMae=float(cv2.absdiff(q,aligned)[valid].mean()))
    # Match central luminance and contrast on common support only. Changes can
    # also affect these quantiles. Never interpret the fitted terms as camera EXIF.
    x0,xm,x1=np.percentile(aligned[valid],[25,50,75])
    y0,ym,y1=np.percentile(q[valid],[25,50,75])
    metrics.update(medianDifference=float(ym-xm),beforeIqr=float(x1-x0),afterIqr=float(y1-y0))
    if x1<=x0 or y1<=y0:
        return metrics
    gain=float((y1-y0)/(x1-x0))
    offset=float(ym-gain*xm)
    aligned*=gain
    aligned+=offset
    np.clip(aligned,0,255,out=aligned)
    residual=cv2.absdiff(q,aligned)
    residual[~valid]=0
    shape=(ROWS,HEIGHT//ROWS,COLS,WIDTH//COLS)
    mass=residual.reshape(shape).sum(axis=(1,3),dtype=np.float64)
    support=valid.reshape(shape).sum(axis=(1,3))
    total=float(mass.sum())
    metrics.update(gain=gain,offset=offset,compensatedMae=total/n,
                   gridRows=ROWS,gridColumns=COLS)
    if total>0:
        shares=mass/total
        support_shares=support/n
        peak=int(np.argmax(mass))
        metrics.update(regionalConcentration=float(np.abs(shares-support_shares).sum()*.5),
                       peakRow=peak//COLS,peakColumn=peak%COLS,
                       peakResidualShare=float(shares.flat[peak]),
                       peakValidAreaShare=float(support_shares.flat[peak]))
    return metrics


def measurement(pair):
    previous,current,gray0,gray1,prior,H=pair
    result=timing(previous,current)
    result.update(fromFrameSha256=previous[1], toFrameSha256=current[1],
                  registrationSha256=current[7])
    if result['comparableEndpoints']:
        result.update({k:prior[k] for k in ('matches','inliers','inlierRatio','coverageCells','globalShiftPx640')
                       if _number(prior.get(k))})
        started=time.perf_counter_ns()
        result.update(spatial(gray0,gray1,H))
        result['computeUs']=(time.perf_counter_ns()-started)//1000
    return result


def publish(root, pending, status):
    """One replace-only snapshot, independent of the calibration status file."""
    data={}
    failures=0
    for source,pair in pending.items():
        row=status.get(source) or {}
        cur=pair[1]
        if (row.get('frameSha256'),row.get('lensEpoch'),row.get('registrationSha256'))!=(cur[1],cur[6],cur[7]):
            continue
        try:
            metrics=measurement(pair)
            json.dumps(metrics,allow_nan=False)
            data[source]=metrics
        except Exception:
            failures+=1
    if not data and not failures:
        return
    payload=json.dumps(dict(schema=1,updatedAtUnixUs=time.time_ns()//1000,
                            failures=failures,sources=data),allow_nan=False,separators=(',',':'))
    dest=root/'registration-frame-deltas.json'
    tmp=dest.with_suffix('.tmp')
    tmp.write_text(payload,encoding='utf8')
    os.replace(tmp,dest)
