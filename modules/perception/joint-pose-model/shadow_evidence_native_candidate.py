"""Read-only adapters for actual Housebot archive and sampled native/browser evidence.
No device ownership, decoder, sensor request, live loop, or inferred camera clock.
"""
import datetime as dt,hashlib,json,pathlib,re,sqlite3,time,sys
from contextlib import closing
import numpy as np
from joint_pose_geometry import room_frame

def read(p):return json.loads(pathlib.Path(p).read_text(encoding='utf-8-sig'))
def digest(b):return hashlib.sha256(b).hexdigest()
def timestamp(s):return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
def valid_source(s):return isinstance(s,str)and re.fullmatch(r'[A-Za-z0-9_-]{1,80}',s)
def common_room(state):
    state=pathlib.Path(state);p=state/'calibration/reference-display-transform.json';raw=p.read_bytes();d=json.loads(raw);floor=read(state/'calibration/floor-plane-experiment.json');scale=read(state/'calibration/automatic-body-scale-experiment.json')['results'][0];return np.asarray(d['basis']),room_frame(floor['normal_display'],floor['offset_display'],scale),digest(raw)
def source_registry(state):
    state=pathlib.Path(state);sources=[]
    for c in read(state/'station-room.json').get('cameras',[]):
        if valid_source(c.get('id')):sources.append(c['id'])
    for p in (state/'local-camera-sensors').glob('*.json'):
        if valid_source(p.stem):sources.append(p.stem)
    return list(dict.fromkeys(sources))

def archive_envelope(frame_doc,raw):
    """From existing representative cohort bundle/actual historical archive, preserving exact bytes and independent observation receipt."""
    m=frame_doc['historicalMeta'];h=m.get('historicalCalibration')or {};p=frame_doc.get('poseComparator')or {};sha=frame_doc['sha256'];source=frame_doc['source'];assert digest(raw)==sha==m['sha256'] and source==m['source']
    authority=bool(m.get('worldGeometryEligible') and h.get('alignment',{}).get('status')=='stable' and h.get('authorityObservedAt')==m.get('observedAt') and h.get('expectedGeneration')==m.get('registrationGeneration') and h.get('registrationSha256') and h.get('mapTransformSha256') and h.get('registration'))
    comparator=bool(p.get('sha256')==sha and p.get('observedAt')==m.get('observedAt') and p.get('registrationGeneration')==m.get('registrationGeneration') and (not p.get('registrationSha256') or p['registrationSha256']==h.get('registrationSha256')))
    return {'source':source,'frameBytes':raw,'frameSha256':sha,'observedAt':m['observedAt'],'arrivalUnix':frame_doc['arrivalUnix'],'width':m['width'],'height':m['height'],'captureClock':m.get('captureClock'),'geometry':{'verified':authority,'frameSha256':sha,'observedAt':m['observedAt'],'registrationGeneration':m.get('registrationGeneration'),'registrationSha256':h.get('registrationSha256'),'lensEpoch':m.get('lensEpoch'),'mapTransformSha256':h.get('mapTransformSha256'),'camera':h.get('registration')},'observed2d':{'frameSha256':sha,'observedAt':m['observedAt'],'observationId':p.get('observationId'),'poses':[frame_doc['observed2dComparator']]if comparator and frame_doc.get('observed2dComparator') else [],'candidateBoxes':frame_doc.get('candidateBoxes',[])if comparator else []}}

def read_pose_exact(db,source,m):
    try:rows=db.execute("SELECT id,payload FROM observations WHERE source=? AND observed_at=? AND kind='pose' LIMIT 5",(source,m['observedAt'])).fetchall()
    except sqlite3.Error:return {}
    for oid,raw in rows:
        p=json.loads(raw)
        if p.get('brokerFrameSha256')!=m.get('sha256'):continue
        return {'observationId':oid,'frameSha256':m['sha256'],'observedAt':m['observedAt'],'poses':p.get('poses')or [],'candidateBoxes':[x['box']for x in p.get('candidates',[])if x.get('box') is not None],'registrationGeneration':(p.get('camera_motion')or {}).get('registrationGeneration')}
    return {}

def native_sample(state,src,folder='segmentation-input'):
    p=state/folder/f'{src}.json';j=state/folder/f'{src}.jpg'
    try:m=read(p);raw=j.read_bytes();again=read(p)
    except (OSError,ValueError):return None
    if m!=again or m.get('source')!=src or digest(raw)!=m.get('sha256'):return None
    return m,raw

def qualified_sample(state,src,w):
    # Exact current authority and original source observation are required.
    if not valid_source(src) or w.get('state')!='registered' or not w.get('validCameraGeometry'):return None
    marker=w.get('qualifiedFrame') or {}
    if marker.get('frameSha256')!=w.get('frameSha256') or marker.get('observedAt')!=w.get('observedAt'):return None
    row=native_sample(state,src,'calibration/qualified-frame-latest')
    if row is None:return None
    m,_=row
    if m.get('sha256')!=w.get('frameSha256') or m.get('observedAt')!=w.get('observedAt'):return None
    return row

def external_sample(state,src,w,now):
    # Existing local in-memory ring, not a camera or network request. Read only final exact images in last 1.8s.
    sys.path.insert(0,str(state.parent/'research/question-loop-stage'))
    try:
        from external_camera_ring import frames
        rows=frames(src,now-1.8,now+.25)
    except (OSError,ValueError,ImportError):return None
    if not rows:return None
    exact=[(m,b)for _,m,b in rows if m.get('sha256')==w.get('frameSha256') and m.get('observedAt')==w.get('observedAt')]
    if exact:return exact[-1]
    return rows[-1][1:]

def live_envelope(state,source,m,raw,w,authority,db,transform_sha,now):
    if not valid_source(source) or m.get('source')!=source or digest(raw)!=m.get('sha256'):return None
    try:t=timestamp(m['observedAt'])
    except (ValueError,KeyError,TypeError):return None
    if not -.25<=now-t<=1.8:return None
    reg_path=state/'calibration'/f'{source}-registration.json';reg={};regsha=None
    try:rb=reg_path.read_bytes();regsha=digest(rb);reg=json.loads(rb)
    except (OSError,ValueError):pass
    lens=(reg.get('lensCalibration')or {}).get('epoch');generation=reg.get('registeredAt');exact=(authority.get('authority')=='independent-camera-registration' and w.get('validCameraGeometry')is True and w.get('state')=='registered' and w.get('frameSha256')==m['sha256'] and w.get('observedAt')==m['observedAt'] and w.get('registrationSha256')==regsha and w.get('registrationGeneration')==generation and w.get('lensEpoch')==lens and (reg.get('lensCalibration')or {}).get('validated')is True)
    pose=read_pose_exact(db,source,m)
    # Exact camera authority is independent of 2D pose. No mismatch may lend old 2D evidence to a new frame.
    if pose.get('registrationGeneration') and pose['registrationGeneration']!=generation:pose={}
    return {'source':source,'frameBytes':raw,'frameSha256':m['sha256'],'observedAt':m['observedAt'],'arrivalUnix':t,'width':int(m['width']),'height':int(m['height']),'captureClock':m.get('captureClock'),'geometry':{'verified':bool(exact),'frameSha256':w.get('frameSha256'),'observedAt':w.get('observedAt'),'registrationGeneration':generation,'registrationSha256':regsha,'lensEpoch':lens,'mapTransformSha256':transform_sha,'camera':reg},'observed2d':pose}

def collect_once(state,selected_sources=None,request_native=False):
    """At most one sampled exact frame per known generic source; explicit call only. No continuous processing or writes."""
    state=pathlib.Path(state).resolve();basis,room,mapsha=common_room(state);authority=read(state/'camera-calibration-status.json');sources=source_registry(state)if selected_sources is None else selected_sources
    if len(sources)>8 or len(set(sources))!=len(sources)or not all(valid_source(s)for s in sources):raise ValueError('bounded configured source selection')
    ext={p.stem for p in (state/'local-camera-sensors').glob('*.json')};dbpath=(state/'observations.sqlite').as_uri()+'?mode=ro';evidence=[];notices=[]
    with closing(sqlite3.connect(dbpath,uri=True,timeout=.2))as db:
        db.execute('PRAGMA query_only=ON')
        for source in sources:
            w=authority.get('sources',{}).get(source,{});now=time.time();sample=external_sample(state,source,w,now)if source in ext else native_sample(state,source)
            if sample is None:notices.append({'source':source,'reason':'no current exact sampled original'});continue
            m,raw=sample
            try:e=live_envelope(state,source,m,raw,w,authority,db,mapsha,now)
            except (ValueError,KeyError,TypeError):e=None
            if e is None:notices.append({'source':source,'reason':'stale or invalid sampled original'});continue
            if request_native and source not in ext and e['geometry']['verified']:
                # Never join clocks/geometry by source alone: read_native checks exact parent SHA,
                # source, observedAt, transport & decoder epochs, source PTS and timebase.
                from native_roi_ring import read_native,request_native as renew_native_request
                renew_native_request(state/'native-roi-ring',source)
                native=read_native(state/'native-roi-ring',m)
                if native is not None:
                    rgb,native_receipt=native
                    e['nativeFrame']={'rgb':rgb,'receipt':native_receipt}
            evidence.append(e)
    return evidence,basis,room,notices



