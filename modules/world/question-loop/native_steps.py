"""Numerical refinement of a measured change using the same two original frames as witnesses."""
from pathlib import Path
from collections import defaultdict
from bisect import bisect_right
from fractions import Fraction
import io,hashlib,time
import cv2,numpy as np,av
import camera_replay as source
from sample_lineage import us
import sensor_archive as archive
import sensory_workspace as sw
cv2.setNumThreads(1)
def grid(buf,area):
    w,h=area['parentSize'];l,t,r,b=area['bounds']
    im=cv2.imdecode(np.frombuffer(buf,np.uint8),cv2.IMREAD_COLOR)
    if im is None or im.shape[:2]!=(h,w):raise ValueError('inconsistent camera dimensions')
    ny=min(24,max(1,(b-t)//6));nx=min(24,max(1,(r-l)//6))
    native=cv2.resize(im[t:b,l:r],(nx,ny),interpolation=cv2.INTER_AREA).reshape(-1,3).astype('f')
    outer=im[::24,::24].reshape(-1,3);yy,xx=np.mgrid[0:h:24,0:w:24]
    external=((xx<l)|(xx>=r)|(yy<t)|(yy>=b)).ravel()
    shift=np.median(outer[external],axis=0)if external.any()else np.zeros(3)
    return native,native-shift.astype('f')
def _endpoints(state,src,record):
    results=[]
    for name in ('before','after'):
        ref=record['boundary'][name];t=us(ref['observedAt'])/1e6
        choices=[m for ts,m in archive.metadata(state,src,t-.000001,t+.000001,'video-frame')
                if m['source']==src and m['observedAt']==ref['observedAt'] and m['sha256']==ref['parentSha256']]
        if len(choices)!=1:return
        target=source._target(choices[0])
        if target is None:return
        pts,sha,size,c=target
        results.append((t,pts,sha,size,(c['decoderEpoch'],c['transportEpoch'],choices[0].get('lensEpoch'))))
    a,b=results
    if a[0]<b[0] and a[1]<b[1] and a[3:]==b[3:] and all(a[4]):
        return results
def native_packet_times(data,start,end):
    with av.open(io.BytesIO(data),mode='r',format='mpegts')as c:
        if len(c.streams.video)!=1:return []
        stream=c.streams.video[0];out=[]
        for pkt in c.demux(stream):
            if pkt.pts is None or not pkt.time_base or pkt.pos is None:continue
            t=pkt.pts*pkt.time_base*90000
            if t.denominator!=1:continue
            if start<=t<=end:out.append((int(t),pkt.pos))
    return sorted(out)
def detail(state,area,record,allowed):
    src=area['source'];sw._scope([src],allowed)
    ends=_endpoints(state,src,record);d=source.directory(state,src)
    if not d or not ends:return
    x,y=ends
    if list(x[3])!=area['parentSize'] or x[4][-1]!=area.get('lensEpoch'):return
    start=max(x[0]-3,time.time()-archive.WEEK);end=y[0]+1
    for epoch,data,index in source._streams(d,src,start,end,locations=True):
        packets=native_packet_times(data,x[1],y[1])
        pts=[t for t,_ in packets]
        if len(pts)<2 or pts[0]!=x[1]or pts[-1]!=y[1]or len(pts)!=len(set(pts)):continue
        raw=dict(source._decode(data,pts,*x[3]))
        if set(pts)!=set(raw):continue
        hashes=[hashlib.sha256(raw[p]).hexdigest()for p in pts]
        if hashes[0]!=x[2]or hashes[-1]!=y[2]:continue
        clocks=[_clock(data,index,pos,t)for t,pos in packets]
        if any(k is None for k in clocks):continue
        base,corr=map(np.asarray,zip(*(grid(raw[p],area)for p in pts)))
        d0=np.abs(corr-corr[0]).mean(axis=(1,2));d1=np.abs(corr-corr[-1]).mean(axis=(1,2))
        costs=d0.cumsum()[:-1]+d1[::-1].cumsum()[::-1][1:]
        best=int(np.argmin(costs))
        jumps=np.abs(np.diff(base,axis=0)).mean(axis=(1,2))
        step=np.diff(pts)
        outside=np.maximum(0,(d0+d1-d0[-1])/2)
        obs=[dict(sourcePts90k=t,jpegSha256=sha,fromStartMs=round((t-x[1])/90,5),
                 distanceFromFirst=round(float(l),4),distanceFromLast=round(float(r),4),
                 outsideEndpointRange=round(float(extra),4),**clock)
             for t,sha,l,r,extra,clock in zip(pts,hashes,d0,d1,outside,clocks)]
        delays=[round(ts*1000-int(item['packetUtcNs'])/1.e6,4) for ts,item in ((x[0],clocks[0]),(y[0],clocks[-1]))]
        result=dict(samples=len(pts),archiveEpoch=epoch,bracketIndices=[best,best+1],
              endpointDecodedArrivalMinusPacketMs=delays,
              sourceSpanMs=round((pts[-1]-pts[0])/90,5),stepMs=round(float(step[best])/90,5),
              largestSpacingMs=round(float(max(step))/90,5),support=bool(d0[best]<d1[best] and d1[best+1]<d0[best+1]),
              largestStepIndex=int(np.argmax(jumps)),adjacentDifference=round(float(jumps[best]),4),
              meanEndpointDifference=round(float(d0[-1]),4),observations=obs,
              strongestExcursionIndex=int(np.argmax(outside)),maxOutsideEndpointRange=round(float(np.max(outside)),4))
        if x[0]<time.time()-archive.WEEK or d!=source.directory(state,src):return
        return result,raw

def _clock(data,index,pos,pts):
    # Independently verify that the demuxer points at the start of the
    # video PES with the matching 33-bit presentation timestamp.
    packet=data[pos:pos+188]
    if pos<0 or len(packet)!=188 or packet[0]!=0x47 or packet[1]&0xC0!=0x40 or not packet[3]&0x10:return
    offset=4+(1+packet[4] if packet[3]&0x20 else 0)
    header=packet[offset:]
    if len(header)<14 or header[:3]!=b'\0\0\1' or not (0xe0<=header[3]<=0xef) or not header[7]&0x80:return
    v=header[9:14]
    if not all(v[j]&1 for j in (0,2,4)):return
    direct=((v[0]>>1&7)<<30)|(v[1]<<22)|((v[2]>>1)<<15)|(v[3]<<7)|(v[4]>>1)
    if direct!=pts%(1<<33):return
    i=bisect_right(index,pos,key=lambda row:row[0])-1
    if i<0:return
    offset,stamp,mono,n=index[i]
    if not offset<=pos<offset+n:return
    # Preserve exact ns even through clients with only binary64 numeric transport.
    return dict(packetUtcNs=str(stamp),packetMonotonicNs=str(mono),packetByte=pos-offset,
                datagramSha256=hashlib.sha256(data[offset:offset+n]).hexdigest())

METHOD='archive-packet-timing-1'
NOTE=('Frame positions within a measured image transition. Source PTS differences are relative. '
      'Packet clocks describe the receiving datagram containing the start of each encoded video packet. '
      'They are not exposure times. The closest endpoint split can differ from the largest change. '
      'Unseen pictures, real onset, identity and cause remain unknown.')

def _view(src,obs,epoch,bounds,size,raw,*,full=False):
    import local_clip_broker as ring
    from datetime import datetime,timezone,timedelta
    at=(datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(microseconds=int(obs['packetUtcNs'])//1000)).isoformat(timespec='microseconds')
    w,h=size;l,t,r,b=bounds
    clock={k:obs[k]for k in ('packetUtcNs','packetMonotonicNs','packetByte','datagramSha256','sourcePts90k','jpegSha256')}
    meta=dict(source=src,width=w,height=h,sha256=obs['jpegSha256'],observedAt=at,
        frameVersion=METHOD+':'+epoch+':'+str(obs['sourcePts90k'])+':'+obs['jpegSha256'],
        mediaType='video-frame',worldGeometryEligible=False,timeBasis=NOTE,
        imageCoordinateUnits='normalized parent [0,1]',
        transportFrame=dict(method=METHOD,archiveEpoch=epoch,**clock))
    if full:
        if [0,0,w,h]!=list(bounds) or ring.digest(raw)!=obs['jpegSha256']:raise ValueError('inconsistent source image')
        meta['transportFrame']['fullRaster']=True
        meta['timeBasis']='Receiver time of archived packet start. Locally decoded frame. No optical exposure time or camera registration.'
        return meta,raw
    v,data=ring.image_region(meta,raw,[(l+.25)/w,(t+.25)/h,(r-.25)/w,(b-.25)/h])
    if v['region']['pixelBounds']!=bounds or ring.digest(data)!=v['sha256']:raise ValueError('crop identity changed')
    return v,data

def replay(state,view,allowed):
    src=view['source'];sw._scope([src],allowed)
    witness=view['transportFrame']
    if witness.get('method')!=METHOD or view.get('annotated') or view.get('derivation'):return
    meta=sw.sensor_view(view);d=source.directory(state,src)
    pts=witness['sourcePts90k'];at=int(witness['packetUtcNs'])/1.e9
    if not d or not 0<=time.time()-at<archive.WEEK:return
    try:
        for epoch,data,index in source._streams(d,src,max(time.time()-archive.WEEK,at-3),at+1,locations=True):
            if epoch!=witness['archiveEpoch']:continue
            packets=native_packet_times(data,pts,pts)
            if len(packets)!=1:continue
            clock=_clock(data,index,packets[0][1],pts)
            if not clock or any(v!=witness[k]for k,v in clock.items()):continue
            for t,raw in source._decode(data,[pts],*meta['parentSize']):
                if t!=pts or hashlib.sha256(raw).hexdigest()!=witness['jpegSha256']:continue
                v,crop=_view(src,witness,epoch,meta['bounds'],meta['parentSize'],raw,full=witness.get('fullRaster')is True)
                if not (v['sha256']==view['sha256']and v['observedAt']==view['observedAt']
                        and v.get('parentSha256')==view.get('parentSha256')and v['frameVersion']==view['frameVersion']):continue
                if time.time()-at<archive.WEEK and d==source.directory(state,src):return crop
    except (ValueError,OSError,source.subprocess.SubprocessError):return

def search(state,db,store,cams,allowed,known,args,base,offset,limit):
    import history_sensor as h
    ident=args.get('artifactId')
    if not ident and args.get('senseRequestId'):
        _,items=sw._selected(store,{'senseRequestId':args['senseRequestId']},allowed)
        choices=[x for x in items if x['kind']=='regional-appearance']
        if len(choices)==1:ident=choices[0]['artifactId']
    if not ident:raise ValueError('a measured regional change is required')
    prior=sw.read_item(store,ident,allowed_sources=allowed,known_at=known)
    if prior['kind']!='regional-appearance' or prior['source']not in cams:
        raise ValueError('select a camera measurement in scope')
    src=prior['source'];sw._scope([src],allowed)
    area=prior['payload']['area'];entry=prior['payload']['details']
    if area['source']!=src:raise ValueError('camera source mismatch')
    base=dict(base,kind='frame-step',sources=[src],meaning=NOTE,regionalArtifactId=ident)
    try:found=detail(state,area,entry,allowed)
    except (ValueError,OSError,source.subprocess.SubprocessError):found=None
    if not found:
        return dict(base,status='unavailable',reason='Both original boundary pictures and a matching recorded camera stream are required.',result=[],total=0)
    values,buffers=found;records=values['observations']
    if any(int(v['packetUtcNs'])>known*1.e9 for v in records):
        return dict(base,status='unavailable',reason='Packet outside the knowledge time.',result=[],total=0)
    rid=sw._sha([METHOD,ident,values])
    if args.get('sequenceSha256')and args['sequenceSha256']!=rid:
        return dict(base,status='unavailable',reason='Original camera evidence changed.',result=[],total=0)
    pictures=[_view(src,row,values['archiveEpoch'],area['bounds'],area['parentSize'],buffers[row['sourcePts90k']])[0] for row in records]
    start=min(p['observedAt']for p in pictures);end=max(p['observedAt']for p in pictures)
    period=dict(startAt=start,endAt=end)
    req=sw.envelope('sense_history',rid,[src],end,interval=period)
    rows=[]
    with sw.connection(store,True)as c:
        for i,(record,picture) in enumerate(zip(records,pictures)):
            image=sw.image_artifact(c,req,picture,i,parents=[ident])
            rows.append(dict(record,index=i,packetAt=picture['observedAt'],imageId=image['artifactId'],
               original=dict(artifactId=image['artifactId'],format='original')))
        summary={k:v for k,v in values.items()if k!='observations'}
        highlights=sorted(set([0,len(rows)-1,*summary['bracketIndices'],summary['strongestExcursionIndex'],
                         summary['largestStepIndex'],summary['largestStepIndex']+1]))
        summary['inspect']=[dict(index=i,original=rows[i]['original'])for i in highlights]
        summary['sampledBoundary']=entry['splitBetween']
        proof=sw.add(c,req,'frame-step','interval',dict(records=rows),source=src,parents=[ident,*[r['imageId']for r in rows]],
                 interval=period,basis=NOTE,frameTiming=summary)
        req['observations']=[sw.compact(proof)];req['evidenceIds']=proof['evidenceIds']
        sw.finish(c,req,NOTE)
    if db:sw._new_evidence(db,store,[proof],allowed)
    out=dict(base,artifactId=proof['artifactId'],senseRequestId=rid,evidenceIds=proof['evidenceIds'],result=rows[offset:offset+limit],
                sequenceSha256=rid,total=len(rows),offset=offset,measurement=summary,packetInterval=period)
    if offset+limit<len(rows):
        out['nextPage']=dict(kind='frame-step',sources=[src],artifactId=ident,limit=limit,offset=offset+limit,sequenceSha256=rid)
    return out
