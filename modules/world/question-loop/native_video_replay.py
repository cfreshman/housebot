"""Query-local decode of retained original MPEG-TS; never claims sampled JPEG identity.

The packet containing an original video PES start maps to a timestamped datagram.
Decoded frame PTS matches that packet independently; packet receive time is not
decoder arrival, exposure time, or a calibrated camera pose.
"""
import bisect, datetime as dt, hashlib, io, json, re, struct, time
from pathlib import Path
from fractions import Fraction
from sensor_archive import policy, WEEK
ENTRY=struct.Struct("<QQQI")
NAME=re.compile(r"camera-(\d{10})-([0-9a-f]{32})\.idx$")
MAX_QUERY=10
def iso(ns): return (dt.datetime(1970,1,1,tzinfo=dt.timezone.utc)+dt.timedelta(microseconds=ns//1000)).isoformat()
def native_frames(state,source,start,end,*,sample_hz=None):
    """Yield original decoded frames, or deterministic query-local 2 Hz views.
    No archive writes. Video packet position and source PTS establish provenance.
    """
    root=policy(state);lo,hi=int(start*1e9),int(end*1e9)
    if root is None or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",source):return []
    if not 0<end-start<=MAX_QUERY or start<time.time()-WEEK:return []
    if sample_hz is not None and not 0<sample_hz<=30:raise ValueError("invalid sample rate")
    # Include preceding GOP bytes and future packets required for reordered frames.
    # Data read is bounded, the selection remains strictly within requested range.
    start_pad=lo-6_000_000_000;end_pad=hi+2_000_000_000
    directory=(root/"transport"/source).resolve()
    if directory.parent!=(root/"transport").resolve():return []
    epochs={}
    for minute in range(start_pad//60_000_000_000,end_pad//60_000_000_000+1):
        for idx in sorted(directory.glob("camera-%010d-*.idx"%minute)):
            m=NAME.fullmatch(idx.name)
            if not m:continue
            try:
                # Index is 28 bytes per received datagram. Validate only committed
                # byte bounds, original offsets, and exact complete record lengths.
                ts=idx.with_suffix(".ts")
                raw=idx.read_bytes();size=ts.stat().st_size
                rows=[(utc,mono,off,n) for utc,mono,off,n in ENTRY.iter_unpack(raw[:len(raw)//ENTRY.size*ENTRY.size]) if start_pad<=utc<=end_pad and 0<n<=65535 and off+n<=size]
                if not rows:continue
                if any(b[2]!=a[2]+a[3] or b[0]<a[0] for a,b in zip(rows,rows[1:])):continue
                with ts.open("rb") as f:
                    f.seek(rows[0][2]);payload=f.read(rows[-1][2]+rows[-1][3]-rows[0][2])
                if len(payload)!=sum(r[3] for r in rows):continue
                epochs.setdefault(m[2],[]).append((idx.stem,rows,payload))
            except (OSError,ValueError):continue
    result=[]
    import av
    for epoch,parts in epochs.items():
        parts.sort(key=lambda x:x[1][0][0]);offsets=[];anchors=[];buf=bytearray()
        for name,rows,payload in parts:
            for utc,mono,off,n in rows:
                offsets.append(len(buf)+off-rows[0][2]);anchors.append((utc,mono,off,n,name))
            buf.extend(payload)
        if not buf:continue
        by_pts={};last_selected_ns=None
        try:
            with av.open(io.BytesIO(buf),mode="r",format="mpegts") as container:
                video=container.streams.video[0];video.thread_count=1
                for packet in container.demux(video):
                    if packet.pos is not None and packet.pos>=0 and packet.pts is not None and packet.time_base is not None:
                        i=bisect.bisect_right(offsets,packet.pos)-1
                        if i>=0 and offsets[i]<=packet.pos<offsets[i]+anchors[i][3]:
                            k=Fraction(packet.pts)*Fraction(packet.time_base)
                            by_pts.setdefault(k,[]).append((i,packet.pos-offsets[i]))
                    try:frames=packet.decode()
                    except av.error.FFmpegError:continue
                    for frame in frames:
                        if frame.pts is None or frame.time_base is None:continue
                        k=Fraction(frame.pts)*Fraction(frame.time_base)
                        found=by_pts.pop(k,[])
                        if len(found)!=1:continue
                        i,delta=found[0];utc,mono,off,n,name=anchors[i]
                        if not lo<=utc<=hi:continue
                        if sample_hz is not None and last_selected_ns is not None and utc-last_selected_ns<1e9/sample_hz:continue
                        last_selected_ns=utc
                        # Raw native video cannot prove historical registration or exact JPEG hash.
                        image=frame.to_image().convert("RGB");jpg=io.BytesIO()
                        image.save(jpg,format="JPEG",quality=90,subsampling=0);raw=jpg.getvalue();digest=hashlib.sha256(raw).hexdigest()
                        observed=iso(utc);tb=Fraction(frame.time_base)
                        meta={"source":source,"mediaType":"video-frame","observedAt":observed,"sha256":digest,
                              "width":image.width,"height":image.height,"sourceFrameWidth":image.width,"sourceFrameHeight":image.height,
                              "frameVersion":"native-replay:"+epoch+":"+str(frame.pts)+":"+str(tb)+":"+digest,
                              "replayOrigin":"archived-native-transport-redecode","originalSampledJpeg":False,
                              "timeBasis":"UTC receive timestamp of datagram containing video presentation packet start; not exposure or decoded arrival",
                              "worldGeometryEligible":False,"imageCoordinateUnits":"normalized parent [0,1]",
                              "nativeTransport":{"epoch":epoch,"segment":name,"datagramOffset":off,"datagramLength":n,"packetOffsetWithinDatagram":delta,
                                                 "receivedUtcNs":utc,"receivedMonotonicNs":mono},
                              "captureClock":{"transportEpoch":epoch,"decoderEpoch":"native-replay:"+epoch,"sourcePts":int(frame.pts),
                                              "sourceTimebaseNumerator":tb.numerator,"sourceTimebaseDenominator":tb.denominator,
                                              "captureTimeBasis":"PTS relative to source transport epoch; no shutter time","estimatedCaptureAt":None}}
                        result.append((utc/1e9,meta,raw))
        except (OSError,ValueError,IndexError,av.error.FFmpegError):continue
    result.sort(key=lambda x:x[0]);seen=set();out=[];last=None
    for row in result:
        t,m,_=row;k=(m["nativeTransport"]["epoch"],m["captureClock"]["sourcePts"],m["captureClock"]["sourceTimebaseDenominator"])
        if k in seen:continue
        seen.add(k)
        if sample_hz is not None and last is not None and t-last<1/sample_hz:continue
        out.append(row);last=t
    return out
