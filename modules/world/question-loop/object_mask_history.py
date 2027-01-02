"""On-demand official video mask propagation over an existing selected clip.
Never runs capture/detection, never publishes a physical object or identity.
"""
from pathlib import Path
import base64,json,os,subprocess
import numpy as np
import sensory_workspace as sw
from frame_timeline import identity
from mask_geometry import decode_mask,encode_mask
from efficienttam_native_clip import MODEL,REVISION

WEIGHT_SHA='7d4d652a465f0081391050932f45d8a66768ccc99c8ea393ce8a5927e83f3b9b'
BASIS=('Official EfficientTAM mask memory initialized by one exact retained detector mask. '
       'Predicted visibility at sampled source-clock exposures only; not new detector observations, '
       'physical identity, unseen path, or world geometry.')

def plan(video,seed,members):
    if video.get('kind')!='video' or seed.get('kind')!='mask' or seed.get('source')!=video.get('source'):
        raise ValueError('choose one retained video and one original mask from that source')
    sv=seed['payload']['view']
    if sv.get('derivation',{}).get('format') in ('overlay','map','crop'):
        raise ValueError('full original source mask required')
    sk=identity(sv)
    if sk is None: raise ValueError('seed source clock unavailable')
    matches=[i for i,x in enumerate(members) if x['kind']=='image' and
             x['source']==video['source'] and x['payload']['view']['sha256']==sv['sha256'] and
             identity(x['payload']['view'])==sk]
    if len(matches)!=1: raise ValueError('seed must identify one exact clip exposure')
    chosen=[]
    for x in members[matches[0]:]:
        v=x['payload'].get('view') or {}; k=identity(v)
        if k is None or k[:2]!=sk[:2]: break
        if x['kind']!='image' or x['source']!=video['source'] or v.get('derivation',{}).get('format') in ('overlay','map','crop'):
            raise ValueError('original selected video images required')
        if chosen and k[2]<=chosen[-1][0][2]: raise ValueError('non-increasing presentation time')
        chosen.append((k,x))
    if len(chosen)<2: raise ValueError('no later comparable source-clock frames')
    mask=decode_mask(seed['payload']['mask'])
    return chosen,mask

def compare_existing(store,video,seed,allowed,known):
    # Reuse the exact detector associations only if the same seed was part of
    # an existing ByteTrack track. No new detection or inferred association.
    with sw.connection(store) as c:
        rows=c.execute("select id from artifacts where json_extract(doc,'$.kind')='object-track-hypotheses' and json_extract(doc,'$.payload.sourceVideoArtifactId')=?",(video['artifactId'],)).fetchall()
    for row in rows:
        try: result=sw.read_item(store,row[0],allowed_sources=allowed,known_at=known)
        except (ValueError, LookupError): continue
        for track in result['payload']['tracks']:
            if any(a['maskArtifactId']==seed['artifactId'] for a in track['observations']):
                return result['artifactId'],{a['imageArtifactId']:a['maskArtifactId'] for a in track['observations']}
    return None,{}

def native(state,frames,bitmap):
    # The ordinary history interpreter need not contain a GPU stack. Use the
    # locally installed compatible runtime in one owned child, no listener.
    config=Path(state)/'efficienttam-provider.json'
    if not config.is_file(): return None,'local EfficientTAM provider not configured'
    cfg=json.loads(config.read_bytes())
    python=Path(cfg['python']);runtime=Path(cfg['runtimeRoot']);device=cfg.get('device','cpu')
    if not python.is_absolute() or not python.is_file() or not runtime.is_absolute(): return None,'local EfficientTAM runtime unavailable'
    if not (runtime/'efficienttam_ti_512x512.pt').is_file() or not (runtime/'efficient_track_anything'/'build_efficienttam.py').is_file(): return None,'local EfficientTAM dependency unavailable'
    job=dict(schema=1,device=device,runtimeRoot=str(runtime),checkpointSha256=WEIGHT_SHA,seed=encode_mask(bitmap),frames=[
        dict(jpeg=base64.b64encode(f['jpeg']).decode('ascii'),sha256=f['sha256'],sourceClock=[f['sourceClock'][0],f['sourceClock'][1],f['sourceClock'][2].numerator,f['sourceClock'][2].denominator]) for f in frames])
    env=dict(os.environ,PYTHONIOENCODING='utf-8',HF_HUB_OFFLINE='1')
    try:
        p=subprocess.run([str(python),str(Path(__file__).with_name('efficienttam_worker.py'))],
            input=json.dumps(job,separators=(',',':')),capture_output=True,text=True,encoding='utf-8',env=env,
            timeout=150,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except (OSError,subprocess.TimeoutExpired): return None,'local EfficientTAM worker unavailable or timed out'
    if p.returncode: return None,'local EfficientTAM worker failed'
    r=json.loads(p.stdout)
    if r.pop('schema')!=1 or r['model']!=MODEL or r['revision']!=REVISION or r['checkpointSha256']!=WEIGHT_SHA or r['device']!=device:raise ValueError('local model receipt mismatch')
    if len(r['frames'])!=len(frames):raise ValueError('incomplete local model receipt')
    for i,x in enumerate(r['frames']):
        if x['index']!=i or x['sourceSha256']!=frames[i]['sha256']:raise ValueError('local frame receipt mismatch')
        x['mask']=decode_mask(x['mask'])
        if x['mask'].shape!=bitmap.shape:raise ValueError('local model raster mismatch')
    return r,None

def run(state,db,store,args,allowed):
    known=args.get('knownAt')
    video=sw.read_item(store,args['artifactId'],allowed_sources=allowed,known_at=known)
    seed=sw.read_item(store,args['exampleArtifactId'],allowed_sources=allowed,known_at=known)
    source=video['source'];sw._scope([source],allowed)
    members=[sw.read_item(store,x,allowed_sources=allowed,known_at=known) for x in video['derivedFrom']]
    chosen,bitmap=plan(video,seed,members)
    rid=sw._sha(['efficienttam-mask-propagation-v1',REVISION,WEIGHT_SHA,video['artifactId'],seed['artifactId'],[x['artifactId'] for _,x in chosen]])
    with sw.connection(store) as c:
        existing=c.execute("select id from artifacts where json_extract(doc,'$.senseRequestId')=? and json_extract(doc,'$.kind')='object-mask-propagation'",(rid,)).fetchone()
    if existing:
        item=sw.read_item(store,existing[0],allowed_sources=allowed)
        return dict(status='ok',artifactId=item['artifactId'],senseRequestId=rid,evidenceIds=item['evidenceIds'],sourceArtifactId=video['artifactId'],newObservation=False,reused=True,**item['payload'])
    # An unconfigured clean install does not decode media or launch a model.
    if not (Path(state)/'efficienttam-provider.json').is_file():
        return dict(status='unavailable',reason='local EfficientTAM provider not configured',newObservation=False)
    frames=[]
    for key,item in chosen:
        with sw.connection(store) as c: v,raw=sw._load(c,item,allowed,state=state)
        if identity(v)!=key or v['sha256']!=item['payload']['view']['sha256']: raise ValueError('retained source image changed')
        frames.append(dict(jpeg=raw,sha256=v['sha256'],sourceClock=key))
    prediction,reason=native(state,frames,bitmap)
    if reason:return dict(status='unavailable',reason=reason,newObservation=False)
    native_rows=prediction.pop('frames')
    track_id,existing_masks=compare_existing(store,video,seed,allowed,known)
    parents=[video['artifactId'],seed['artifactId']]
    if track_id: parents.append(track_id)
    rows=[]
    for (key,item),m in zip(chosen,native_rows,strict=True):
        assert m['sourceSha256']==item['payload']['view']['sha256']
        image_id=item['artifactId'];parents.append(image_id)
        pred=m['mask'];encoded=encode_mask(pred)
        comparison=None
        if image_id in existing_masks:
            ref=sw.read_item(store,existing_masks[image_id],allowed_sources=allowed,known_at=known)
            if ref['payload']['view']['sha256']!=m['sourceSha256']: raise ValueError('comparison mask image mismatch')
            truth=decode_mask(ref['payload']['mask'])
            if truth.shape!=pred.shape:raise ValueError('comparison mask raster mismatch')
            union=int((truth|pred).sum())
            comparison=dict(detectorMaskArtifactId=ref['artifactId'],maskIoU=float((truth&pred).sum()/union) if union else None,basis='Agreement with existing detector, not independent ground truth')
            parents.append(ref['artifactId'])
        rows.append(dict(imageArtifactId=image_id,sourceSha256=m['sourceSha256'],sourceClock=dict(transportEpoch=key[0],decoderEpoch=key[1],secondsNumerator=key[2].numerator,secondsDenominator=key[2].denominator),mask=encoded,visiblePixels=int(pred.sum()),elapsedMs=m['elapsedMs'],existingDetectorComparison=comparison))
    payload=dict(sourceVideoArtifactId=video['artifactId'],seedMaskArtifactId=seed['artifactId'],seedLabel=seed.get('label'),model=prediction,frames=rows,basis=BASIS)
    interval=dict(startAt=chosen[0][1]['observedAt'],endAt=chosen[-1][1]['observedAt'])
    req=sw.envelope('object-mask-propagation',rid,[source],interval['endAt'],interval=interval)
    with sw.connection(store,True) as c:
        obj=sw.add(c,req,'object-mask-propagation','efficienttam',payload,source=source,parents=parents,interval=interval,observed_at=interval['endAt'],basis=BASIS)
        req['observations']=[sw.compact(obj)];req['evidenceIds']=obj['evidenceIds'];sw.finish(c,req,BASIS)
    if db:sw._new_evidence(db,store,[obj],allowed)
    return dict(status='ok',artifactId=obj['artifactId'],senseRequestId=rid,evidenceIds=obj['evidenceIds'],newObservation=False,**payload)
