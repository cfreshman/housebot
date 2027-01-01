"""Read-only owner archive projection. Index queries do not load media bodies."""
import base64,datetime as dt,io,json,math,re,sqlite3,sys,time
from contextlib import closing
from pathlib import Path
SAFE=re.compile(r'^[a-z][a-z0-9-]{0,79}$')
WEEK=604800
def json_file(p):
    try:return json.loads(p.read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):return {}
def parse(t):
    if not isinstance(t,(int,float)) or not math.isfinite(t):raise ValueError('UTC milliseconds required')
    return t/1000
def iso(t):return dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat()
def sources(state):
    from microphone_registry import source_ids
    room=json_file(state/'station-room.json');profiles=json_file(state/'sensor-display-profiles.json').get('cameras',{});rows={}
    for x in room.get('cameras',[]):
        src=x.get('id')
        if isinstance(src,str) and SAFE.fullmatch(src):rows[src]={'id':src,'kind':'camera','label':profiles.get(src,{}).get('label') or x.get('displayName') or src}
    for path in (state/'local-camera-sensors').glob('*.json'):
        x=json_file(path);src=x.get('id')
        if x.get('kind')=='camera' and isinstance(src,str) and SAFE.fullmatch(src):rows[src]={'id':src,'kind':'camera','label':profiles.get(src,{}).get('label') or x.get('displayName') or src}
    for src in source_ids(state):
        if SAFE.fullmatch(src):rows[src]={'id':src,'kind':'microphone','label':{'pc-mic':'PC microphone','pc-mic-echo-cancelled':'PC microphone · echo-cancelled'}.get(src,src)}
    # Resolve labels at read time. Media remains keyed by its original source.
    display=json_file(state/'sensor-display-profiles.json')
    for src, row in rows.items():
        value=display.get(row['kind']+'s',{}).get(src,{})
        if value.get('label'):row['label']=value['label']
    return sorted(rows.values(),key=lambda x:(x['kind'],x['label']))
def bounds(req,max_seconds):
    a,b=parse(req.get('startMs')),parse(req.get('endMs'));now=time.time()
    if not 0<b-a<=max_seconds or a<now-WEEK-60 or b>now+.5:raise ValueError('Outside retained archive interval')
    return max(a,now-WEEK),b
def timeline(state,req):
    from sensor_archive import policy,spool_policy,partition_paths,hour_range,connect
    a,b=bounds(req,WEEK);root=policy(state);selected=req.get('sources')
    known={x['id']:x for x in sources(state)}
    if not isinstance(selected,list) or not selected or len(set(selected))!=len(selected) or any(x not in known for x in selected):raise ValueError('Unknown source')
    count=min(240,max(1,int(req.get('bins',160))));step=(b-a)/count
    out=[]
    if root is None:return {'archiveEnabled':False,'startMs':a*1000,'endMs':b*1000,'bins':count,'lanes':[]}
    spool=spool_policy(state)
    for src in selected:
        kind=known[src]['kind'];media='video-frame' if kind=='camera' else 'audio-window'
        marks=[0]*count
        for h in hour_range(a,b):
            lo=max(a,h*3600);hi=min(b,(h+1)*3600)
            if lo>=hi:continue
            for path in partition_paths(root,src,h,spool[0] if spool else None):
                if not path.is_file():continue
                try:
                    with closing(connect(path)) as d:
                        first=max(0,int((lo-a)/step));last=min(count-1,int((hi-a)/step))
                        for i in range(first,last+1):
                            if marks[i]&1:continue
                            x=max(lo,a+i*step);y=min(hi,a+(i+1)*step)
                            if x<y and d.execute('SELECT 1 FROM sample WHERE source=? AND media=? AND t>=? AND t<? LIMIT 1',(src,media,x,y)).fetchone():marks[i]|=1
                except (OSError,sqlite3.Error):continue
        if kind=='camera':
            directory=(root/'transport'/src).resolve()
            if directory.parent==(root/'transport').resolve() and directory.is_dir():
                for p in directory.glob('camera-*.idx'):
                    m=re.fullmatch(r'camera-(\d{10})-[0-9a-f]{32}\.idx',p.name)
                    if not m:continue
                    t=int(m[1])*60
                    if t+60<=a or t>=b:continue
                    try:
                        if p.stat().st_size<28 or not p.with_suffix('.ts').is_file():continue
                    except OSError:continue
                    first=max(0,int((max(a,t)-a)/step));last=min(count-1,int((min(b,t+60)-a-1e-6)/step))
                    for i in range(first,last+1):marks[i]|=2
        out.append({**known[src],'bins':marks})
    return {'archiveEnabled':True,'startMs':a*1000,'endMs':b*1000,'bins':count,'lanes':out,'basis':'Index presence only, not continuous coverage. Transport markers are packet-index availability; actual decodable frames confirmed only when selected.'}
def preview(raw):
    # Archive bytes are preserved; only owner playback derivative is bounded.
    if len(raw)<=100000:return raw
    from PIL import Image
    with Image.open(io.BytesIO(raw)) as img:
        img.thumbnail((640,640));b=io.BytesIO();img.convert('RGB').save(b,format='JPEG',quality=70);return b.getvalue()
def window(state,req):
    from local_clip_broker import select_clip,samples,make_audio
    a,b=bounds(req,10.01);known={x['id']:x for x in sources(state)}
    cam=req.get('videoSource');mic=req.get('audioSource')
    if not cam and not mic:raise ValueError('Choose a source')
    if cam and known.get(cam,{}).get('kind')!='camera' or mic and known.get(mic,{}).get('kind')!='microphone':raise ValueError('Unknown source')
    items=[];data=bytearray();video_coverage=None;audio_coverage=None;initial=None
    def add(raw,meta):
        if len(data)+len(raw)>12_000_000:raise ValueError('Selected window exceeds playback transport')
        items.append({**meta,'offset':len(data),'length':len(raw)});data.extend(raw)
    if cam:
        # The playback clock starts at a; include one verified recent frame
        # before a for immediate display. Its true timestamp is preserved,
        # and it does not count toward the requested interval's coverage.
        try:
            prior=samples(state,cam,max(a-1.5,time.time()-WEEK),a,'video-frame')
            candidates=[(t,m,raw) for t,m,raw in prior if a-1.5<=t<a]
            if candidates:
                at,m,raw=max(candidates,key=lambda x:x[0])
                initial=(preview(raw),{'kind':'video-frame','mime':'image/jpeg','sourceId':cam,'atMs':at*1000,'initialContext':True,'derivedFromTransport':m.get('replayOrigin')=='archived-native-transport-redecode'})
        except (RuntimeError,OSError,sqlite3.Error):
            pass
        try:
            rec,frames,_=select_clip(state,sources=[cam],start_at=iso(a),end_at=iso(b))
            video_coverage=rec.get('videoCoverage',[{}])[0]
            for m,raw in frames:
                at=dt.datetime.fromisoformat(m['observedAt'].replace('Z','+00:00')).timestamp()*1000
                if a*1000<=at<b*1000:add(preview(raw),{'kind':'video-frame','mime':'image/jpeg','sourceId':cam,'atMs':at,'derivedFromTransport':m.get('replayOrigin')=='archived-native-transport-redecode'})
        except RuntimeError:video_coverage={'source':cam,'status':'unavailable','gaps':[[iso(a),iso(b)]]}
    if mic:
        rows=samples(state,mic,a,b,'audio-window');wav,cov=make_audio(rows,a,b,source=mic);audio_coverage={k:cov.get(k) for k in ('status','gaps','actualStartAt','actualEndAt','runs')}
        def audio(w,c):
            if not w:return
            x=dt.datetime.fromisoformat(c['actualStartAt'].replace('Z','+00:00')).timestamp()*1000
            y=dt.datetime.fromisoformat(c['actualEndAt'].replace('Z','+00:00')).timestamp()*1000
            add(w,{'kind':'audio-run','mime':'audio/wav','sourceId':mic,'startMs':x,'endMs':y})
        audio(wav,cov)
        for lo,hi in cov.get('otherRunsNotReturned',[]):
            x=dt.datetime.fromisoformat(lo.replace('Z','+00:00')).timestamp();y=dt.datetime.fromisoformat(hi.replace('Z','+00:00')).timestamp()
            w,c=make_audio(rows,x,y,source=mic);audio(w,c)
    if initial and len(data)+len(initial[0])<=12_000_000:
        add(*initial);items.insert(0,items.pop())
    return {'startMs':a*1000,'endMs':b*1000,'items':items,'videoCoverage':video_coverage,'audioCoverage':audio_coverage,'byteLength':len(data),'bytesBase64':base64.b64encode(data).decode(),'basis':'Common archive receiver UTC; source exposure and acoustic clocks are not guaranteed synchronized.'}
def main():
    state=Path(sys.argv[1]);req=json.load(sys.stdin)
    if req.get('op')=='sources':return {'sources':sources(state),'retentionSeconds':WEEK,'nowMs':time.time()*1000}
    if req.get('op')=='timeline':return timeline(state,req)
    if req.get('op')=='window':return window(state,req)
    raise ValueError('Unknown archive operation')
if __name__=='__main__':
    try:print(json.dumps(main(),separators=(',',':'),allow_nan=False))
    except Exception as e:print(json.dumps({'error':type(e).__name__}));sys.exit(1)
