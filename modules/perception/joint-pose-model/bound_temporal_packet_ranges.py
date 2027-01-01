"""Select exact video-only original transport ranges around bounded candidate; no transfer/decode."""
import pathlib,struct,hashlib,json,bisect,time,sys,av
root=pathlib.Path(__file__).resolve().parent;d=json.loads((root/'actual-temporal-window-candidate.numeric.json').read_text());a,b=d['windowPacketUtc'];archive=pathlib.Path('E:/HousebotHistory/sensor-v1/transport')
out=[]
for source in ('living','kitchen'):
    name=d['pairs'][0][source]['archiveSegment'];path=archive/source/(name+'.ts');idx=path.with_suffix('.idx');doc=json.loads(path.with_suffix('.json').read_text())
    assert doc['complete'] and doc['collectorQueueDrops']==0 and path.stat().st_size==doc['bytes'] and idx.stat().st_size==doc['datagrams']*28
    raw=idx.read_bytes();rows=list(struct.iter_unpack('<QQQI',raw));offsets=[r[2]for r in rows];tsize=path.stat().st_size
    assert rows[-1][2]+rows[-1][3]==tsize and all(y[2]==x[2]+x[3]for x,y in zip(rows,rows[1:]))
    # One compressed-video demux; no frame decode or GPU. Packet position maps exact datagram.
    keyframes=[];frames=[];start=time.perf_counter()
    with av.open(str(path),mode='r',format='mpegts') as c:
        types=[(s.type,s.id)for s in c.streams];video=c.streams.video[0]
        if any(s.type not in ('video','data') for s in c.streams):raise RuntimeError('non-video stream present; no raw transport may be transferred')
        for p in c.demux(video):
            if p.pos is None or p.pos<0 or p.pts is None:continue
            i=bisect.bisect_right(offsets,p.pos)-1
            if i<0 or p.pos>=offsets[i]+rows[i][3]:continue
            t=rows[i][0]/1e9
            rec=dict(pts=p.pts,timeBase=[p.time_base.numerator,p.time_base.denominator],packetUtc=t,index=i,packetPosition=p.pos)
            if p.is_keyframe:keyframes.append(rec)
            if a<=t<=b:frames.append(rec)
            if t>b+.20:break
    startkey=max((k for k in keyframes if k['packetUtc']<=a),key=lambda k:k['packetUtc'])
    assert frames and len(frames)>=80
    # Include closest PAT datagram before keyframe to carry current program map.
    i=startkey['index'];pat=None
    with path.open('rb') as f:
        for j in range(i,max(-1,i-1500),-1):
            f.seek(rows[j][2]);z=f.read(rows[j][3])
            if any(z[k]==0x47 and z[k+1]&64 and ((z[k+1]&31)<<8|z[k+2])==0 for k in range(0,len(z)-187,188)):
                pat=j;break
    if pat is None:raise RuntimeError('no nearby PAT; do not cut arbitrarily')
    endi=bisect.bisect_right([r[0] for r in rows],int((b+.15)*1e9))-1
    # Source has no audio stream, and exact index slice corresponds to full datagrams.
    off=rows[pat][2];end=rows[endi][2]+rows[endi][3];withopen=path.open('rb')
    with withopen as f:f.seek(off);blob=f.read(end-off)
    assert len(blob)==end-off
    ptsSet={(int(f['pts']),f['timeBase'][0],f['timeBase'][1]) for f in frames}
    witness=[z[source] for z in d['pairs']]
    assert all((w['pts'],1,90000) in ptsSet for w in witness)
    idxbytes=raw[pat*28:(endi+1)*28]
    out.append(dict(source=source,path=str(path),indexPath=str(idx),archiveSegment=name,sourceEpoch=witness[0]['transportEpoch'],archiveEpoch=doc['transportEpoch'],videoOnlyNoAudio=True,streamTypes=types,byteOffset=off,byteLength=len(blob),videoBytesSha256=hashlib.sha256(blob).hexdigest(),indexByteOffset=pat*28,indexByteLength=len(idxbytes),indexSha256=hashlib.sha256(idxbytes).hexdigest(),precedingKeyframe=startkey,windowPacketUtc=[a,b],actualPacketRange=[rows[pat][0]/1e9,rows[endi][0]/1e9],selectedNativeFrameCount=len(frames),firstSelectedPts=frames[0]['pts'],lastSelectedPts=frames[-1]['pts'],exactSampledPtsWitnessCount=len({w['pts'] for w in witness}),headerDemuxSeconds=time.perf_counter()-start))
result=dict(scope='bounded original compressed video+index byte ranges; no transfer; optical synchronization not established',views=out,totalBytes=sum(v['byteLength']+v['indexByteLength']for v in out))
(root/'actual-temporal-byte-ranges.numeric.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)

