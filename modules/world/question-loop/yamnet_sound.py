"""Official YAMNet on exact retained microphone windows; no capture/playback or source attribution."""
import hashlib,time,zipfile,sys
from pathlib import Path
import numpy as np
import sensory_workspace as sw
MODEL=Path(__file__).resolve().parents[1]/'standard-audio-stage'/'yamnet'/'yamnet.tflite'
MODEL_SHA='10c95ea3eb9a7bb4cb8bddf6feb023250381008177ac162ce169694d05c317de'
WINDOW=15600;HOP=7800
_ENGINE=None

def engine():
    global _ENGINE
    if _ENGINE is None:
        if hashlib.sha256(MODEL.read_bytes()).hexdigest()!=MODEL_SHA:
            raise ValueError('unexpected YAMNet model')
        sys.path.insert(0,str(MODEL.parent/'runtime'))
        from ai_edge_litert.interpreter import Interpreter
        with zipfile.ZipFile(MODEL) as z:labels=z.read('yamnet_label_list.txt').decode().splitlines()
        i=Interpreter(model_path=str(MODEL),num_threads=1);i.allocate_tensors()
        x=i.get_input_details()[0];y=i.get_output_details()[0]
        if list(x['shape'])!=[WINDOW] or list(y['shape'])!=[1,521] or len(labels)!=521:raise ValueError('unexpected model contract')
        _ENGINE=i,x['index'],y['index'],labels
    return _ENGINE


SCORE_BASIS='Maximum model class score across fully supported input windows; multi-label hypotheses, not calibrated event probabilities or physical attribution.'
TIME_BASIS='Sample offsets in the exact retained source clip, with nominal recorded callback-basis timestamps. Windows overlap and are classification support, not event onset, duration, or calibrated physical time.'

def _source(state,source_artifact,allowed,known_at=None):
    item=sw.read_item(state,source_artifact,allowed_sources=allowed,known_at=known_at)
    if item['kind']=='sound-change':
        if len(item['derivedFrom'])!=1:raise ValueError('one microphone example required')
        item=sw.read_item(state,item['derivedFrom'][0],allowed_sources=allowed,known_at=known_at)
    if item['kind']!='audio':raise ValueError('one microphone example required')
    return item

def _summary(record,item,*,inference_ms,reused,include_windows=False,labels=None):
    import sample_lineage as sl
    p=record['payload'];windows=p['windows'];classes=p['classLabels']
    if p.get('modelSha256')!=MODEL_SHA or len(classes)!=521 or record['derivedFrom']!=[item['artifactId']]:raise ValueError('sound artifact provenance mismatch')
    out={'status':'ok','sources':item['sources'],'model':'YAMNet','modelSha256':MODEL_SHA,'artifactId':record['artifactId'],'evidenceIds':record['evidenceIds'],'sourceArtifactId':item['artifactId'],'sourceSampleSha256':item['sampleSha256'],'senseRequestId':record['senseRequestId'],'windowCount':len(windows),'topScores':p['topScores'],'inferenceMs':round(inference_ms,3),'scoreMeaning':p['scoreMeaning'],'interval':item['interval'],'reused':reused,'newObservation':False}
    if not include_windows:return out
    if labels is not None and (not isinstance(labels,list) or not labels or any(not isinstance(x,str) or not x.strip() for x in labels)):raise ValueError('sound label list required')
    if labels:
        by_label={label.casefold():i for i,label in enumerate(classes)}
        indices=[]
        for label in labels:
            i=by_label.get(label.casefold())
            if i is None:raise ValueError('label not in the YAMNet released class vocabulary')
            if i not in indices:indices.append(i)
    else:indices=None
    sample=sl.recorded(item['payload']['coverage'])
    if sample is None or sample.wav_sha!=item['sampleSha256'] or sample.count!=item['sampleCount']:raise ValueError('source sample lineage unavailable')
    rows=[]
    for w in windows:
        lo,hi=w['sampleStart'],w['sampleEnd']
        if type(lo)is not int or type(hi)is not int or not 0<=lo<hi<=sample.count or hi-lo!=WINDOW or len(w['scores'])!=521:raise ValueError('invalid retained model support')
        scores=np.asarray(w['scores'],dtype=float)
        if not np.isfinite(scores).all():raise ValueError('nonfinite retained model score')
        top=indices if indices is not None else np.argsort(-scores,kind='stable')[:5]
        rows.append(dict(sampleStart=lo,sampleEnd=hi,startAt=sample.boundary_iso(lo),endAt=sample.boundary_iso(hi),sha256=w['sha256'],scores=[dict(classIndex=int(i),label=classes[i],score=float(scores[i])) for i in top]))
    out.update(sampleRate=p['inputSampleRate'],windowSamples=p['windowSamples'],nominalHopSamples=p['nominalHopSamples'],timeBasis=TIME_BASIS,windows=rows)
    return out

def classify(state,db,source_artifact,allowed,*,known_at=None,include_windows=False,labels=None):
    # An immutable existing derivative is sufficient for a repeated query; do not
    # re-run inference or substitute current audio. Parent ID includes exact digest.
    source_item=_source(state,source_artifact,allowed,known_at)
    parent=source_item['artifactId']
    with sw.connection(state) as c:
        row=c.execute("select id from artifacts where json_extract(doc,'$.kind')='sound-event-hypotheses' and json_extract(doc,'$.derivedFrom[0]')=? and json_extract(doc,'$.payload.modelSha256')=? limit 1",(parent,MODEL_SHA)).fetchone()
        prior=sw._artifact(c,row[0],allowed) if row else None
    if prior:
        result=_summary(prior,source_item,inference_ms=0,reused=True,include_windows=include_windows,labels=labels)
        if db:sw._new_evidence(db,state,[prior],allowed)
        return result
    # Existing immutable reference resolver verifies original sample bytes and boundary lineage.
    import sound_similarity as sim
    item,sample,pcm=sim.resolve(state,parent,allowed)
    if item['artifactId']!=parent or sample.wav_sha!=source_item['sampleSha256']:raise ValueError('source audio changed')
    if len(pcm)<WINDOW:return {'status':'unavailable','reason':'No complete 0.975-second YAMNet input window in retained reference'}
    model,inp,out,classes=engine()
    if labels is not None and (not include_windows or not isinstance(labels,list) or not labels or any(not isinstance(x,str) or not x.strip() or x.casefold() not in {label.casefold() for label in classes} for x in labels)):raise ValueError('valid YAMNet label list required')
    windows=[];start=time.perf_counter()
    offsets=list(range(0,len(pcm)-WINDOW+1,HOP))
    if offsets[-1]!=len(pcm)-WINDOW:offsets.append(len(pcm)-WINDOW)
    for offset in offsets:
        x=pcm[offset:offset+WINDOW];model.set_tensor(inp,x.astype(np.float32)/32768.0);model.invoke()
        scores=model.get_tensor(out)[0].astype(float)
        if not np.isfinite(scores).all():raise ValueError('nonfinite model score')
        windows.append({'sampleStart':offset,'sampleEnd':offset+WINDOW,'sha256':hashlib.sha256(x.tobytes()).hexdigest(),'scores':scores.tolist()})
    cost=(time.perf_counter()-start)*1000
    maxima=np.max([w['scores'] for w in windows],axis=0)
    ranked=[{'classIndex':int(j),'label':classes[j],'score':float(maxima[j])} for j in np.argsort(-maxima,kind='stable')[:5]]
    src=item['source'];span=item['interval']
    # The prior immutable audio/change requests are deliberately not rewritten.
    rid=sw._sha(['yamnet-official',MODEL_SHA,parent,[(w['sampleStart'],w['sha256']) for w in windows]])
    req=sw.envelope('sound-event-hypotheses',rid,[src],span['endAt'],interval=span)
    payload={'model':'Google YAMNet quantized TFLite','modelSha256':MODEL_SHA,'inputSampleRate':16000,'windowSamples':WINDOW,'nominalHopSamples':HOP,'classLabels':classes,'windows':windows,'topScores':ranked,'scoreMeaning':SCORE_BASIS}
    with sw.connection(state,True) as c:
        result=sw.add(c,req,'sound-event-hypotheses','yamnet',payload,source=src,parents=[parent],interval=span,observed_at=span['endAt'],basis=payload['scoreMeaning'])
        req['observations']=[sw.compact(result)];req['evidenceIds']=result['evidenceIds'];sw.finish(c,req,payload['scoreMeaning'])
    if db:sw._new_evidence(db,state,[result],allowed)
    return _summary(result,item,inference_ms=cost,reused=False,include_windows=include_windows,labels=labels)
