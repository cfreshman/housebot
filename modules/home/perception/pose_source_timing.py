"""Per-frame provenance of the existing pose and detector observations. Numeric only."""
from datetime import datetime


def _time(s):
    t=datetime.fromisoformat(s.replace("Z","+00:00"))
    if t.tzinfo is None:raise ValueError("observation time requires offset")
    return t


def source_timing(stamp, clock, enqueued_ns, measured_ns, detector_at):
    """The broker can wait for camera alignment before enqueuing a decoded frame."""
    out={}
    try:
        measured=_time(stamp)
        if detector_at:
            out['detectorOffsetMs']=round((_time(detector_at)-measured).total_seconds()*1000,3)
        c=clock or {}
        arrival=c.get('decodedArrivalMonotonicNs')
        if (type(arrival) is int and 0<arrival<=enqueued_ns<=measured_ns
                and measured==_time(c.get('decodedArrivalAt'))):
            out['decodedToEnqueueMs']=round((enqueued_ns-arrival)/1e6,3)
            out['decodedToResultMs']=round((measured_ns-arrival)/1e6,3)
    except (TypeError,ValueError,AttributeError,OverflowError):
        pass
    return out
