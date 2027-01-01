"""Freeze only the numeric rank order for a query, never PCM or feature vectors."""
from contextlib import contextmanager,closing
from pathlib import Path
import hashlib,json,zlib,time,sqlite3,math
import sensory_workspace as sw
import local_clip_broker as ring
import sample_lineage as sl
import sound_catalog as sc
import sound_shifts as ss

def pack(r):
    if not isinstance(r,ss.Run) or r.sound is not None:raise ValueError('unexpected media in index')
    return [r.source,r.cause,r.origin,r.first,r.last,r.offsets,r.windows,r.cadence,r.jitter]
def unpack(p):
    source,cause,origin,first,last,offsets,windows,cadence,jitter=p
    return ss.Run(source,cause,origin,first,last,offsets,[tuple(v)for v in windows],None,cadence,jitter)
@contextmanager
def cache(folder,*,write=False):
    file=Path(folder)/'sensory-workspace'/'acoustic-pages.sqlite'
    if write:file.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(file.resolve().as_uri()+('?mode=rwc' if write else '?mode=ro'),uri=True,timeout=2))as c:
        if write:
            c.execute('PRAGMA secure_delete=on')
            c.execute('create table if not exists selections(id text primary key, expires real not null, body blob not null)')
            c.execute('delete from selections where expires<=?',(time.time(),))
        else:c.execute('pragma query_only=on')
        with c:yield c
def save(folder,key,runs,events,metrics):
    if not runs:return None
    expires=time.time()+ring.AUDIO_RETENTION
    value=sw.canonical(dict(scope=key,frames=[pack(r)for r in runs],rank=events,stats=metrics)).encode()
    uid=hashlib.sha256(value).hexdigest()
    with cache(folder,write=True)as c:c.execute('insert or ignore into selections values(?,?,?)',(uid,expires,zlib.compress(value,level=2)))
    return uid
def load(folder,uid,scope):
    sw._id(uid)
    try:
        with cache(folder)as c:r=c.execute('select body from selections where id=?and expires>?',(uid,time.time())).fetchone()
        if not r:raise ValueError('unavailable')
        data=zlib.decompress(r[0])
    except (OSError,sqlite3.Error,zlib.error,ValueError):raise ValueError('selection expired or unavailable')from None
    if hashlib.sha256(data).hexdigest()!=uid:raise ValueError('selection changed')
    x=json.loads(data)
    if x['scope']!=scope:raise ValueError('selection inputs changed')
    return [unpack(r)for r in x['frames']],x['rank'],x['stats']

def page(state,db,store,allowed,mic,a,b,known,args,base,offset,limit,kind):
    import history_sensor as hist
    if mic is None:raise ValueError('authorized microphone required')
    sw._scope([mic],allowed)
    search=kind=='sounds-like'
    example=args.get('exampleArtifactId')
    if bool(example)!=search:raise ValueError('choose one original sound example')
    previous=args.get('sequenceSha256')
    if search:
        import sound_similarity as sim
        record=sw.read_item(state,example,allowed_sources=allowed,known_at=known)
        if record.get('source')!=mic:raise ValueError('microphone binding changed')
    scope=dict(kind=kind,microphone=mic,searchWindow=[hist.when(a),hist.when(b)],exampleArtifactId=example,allPeaks=bool(args.get('allPeaks',False)))
    if previous:
        runs,values,info=load(store,previous,scope)
        token=previous
        if search:
            # Only descriptor identity is needed to exclude overlapping samples.
            if record['kind']=='sound-change':record=sw.read_item(state,record['derivedFrom'][0],allowed_sources=allowed,known_at=known)
            ref=sl.recorded(record['payload']['coverage'])
    else:
        if search:
            record,ref,wave=sim.resolve(state,example,allowed)
            runs,values,info=sim.candidates(state,record,ref,wave,a,b,known)
            info['queryArtifactId']=record['artifactId']
            info['queryInterval']=record['interval']
            info['coverage']=sc.spans(runs,ring._audio_ns(a),ring._audio_ns(b))
        else:
            runs,values,info=sc.search(state,a,b,detailed=scope['allPeaks'],through=known,source=mic)
        if any(run.source!=mic for run in runs):raise ValueError('microphone binding changed')
        token=save(store,scope,runs,values,info)if len(values)>offset+limit else None
    if any(run.source!=mic for run in runs):raise ValueError('microphone source mismatch')
    base.update(measurement=info,meaning=('Ranked similarity of centered frequency-band patterns. Disjoint recorded samples only. A high score does not establish a common source or event.' if search else sc.NOTE))
    result=hist.page(values,base,kind,a,b,known,offset,limit,args)
    if token and 'nextPage'in result:result['nextPage']['sequenceSha256']=token
    output=[]
    for rank,value in enumerate(values[offset:offset+limit],offset+1):
        r=runs[value['part']]
        try:
            if search:
                ac=sim.materialize(state,r,value,ref)
                entry=hist.sound_clip(store,db,mic,ac,allowed)
                entry.update(similarity=round(value['score'],5),exampleArtifactId=record['artifactId'],scoreType=sim.VERSION)
            else:
                ac,pos=sc.extract(state,r,value,3.)
                entry=sc.store_event(store,db,allowed,r,value,ac,pos)
                # Interpret the exact retained audio only on the existing on-demand sound-change path.
                # Failure to classify is separate from (and never invalidates) the recorded sound.
                try:
                    import yamnet_sound
                    entry['soundEventHypotheses']=yamnet_sound.classify(store,db,entry['original']['artifactId'],allowed)
                except (ValueError,OSError,RuntimeError,ImportError,sqlite3.Error) as exc:
                    entry['soundEventHypotheses']={'status':'unavailable','reason':type(exc).__name__}
            entry['lookAcrossSources']=dict(kind='together',artifactId=entry['original']['artifactId'])
        except (ValueError,FileNotFoundError):
            entry=dict(status='unavailable',reason='Exact media expired or changed. No replacement selected.',at=ss.iso(value['ns']))
            if search:entry['similarity']=round(value['score'],5)
            else:entry.update(change=value['kind'],salience=value['salience'])
        entry['rank']=rank
        output.append(entry)
    result['result']=output
    if not values:result.update(status='unavailable',reason='No distinct comparable support in the selected interval.')
    return result
