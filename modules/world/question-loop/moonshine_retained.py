"""On-demand local ASR over an exact existing immutable microphone audio reference."""
import base64,hashlib,json,os,subprocess,sys,time,uuid
from pathlib import Path
import sensory_workspace as sw

STAGE=Path(__file__).resolve().parents[1]/'standard-audio-stage'
MODEL=STAGE/'moonshine'/'models'/'download.moonshine.ai'/'model'/'tiny-streaming-en'/'quantized_26_11_02'
EXPECTED={'adapter.ort':'c5f9f7cc98c27a965d8e200816f7e5c07b892712bb30cf07444bbde4ffd38199','cross_kv.ort':'5f68900da4ea20f40fbe67bbec36399f0d47faedbd7198b29abd9dc5f472ef9f','decoder_kv.ort':'6564f2c9a19de44195a53e336e07d05108f14babab57105d623bb68b79572d75','encoder.ort':'617e403b2aae48f2474e0b148bf835deb9510bc8692efeabfe27203959a3256e','frontend.model.ort':'5662679f0e5758646d8eade3bc4b5d9ebda875feb6e696c0cc5f1a08fea2219e','frontend.weights.ort':'55c91d7efab9f7506d7d753131cba72145ff016be3447319fe414a31e13f25b4','streaming_config.json':'74fe5ddeb d63b17caf59e8a3b18c17547ff7bce1642050edbb1c3962674f8950'.replace(' ',''),'tokenizer.bin':'6884b35fd6377d4c4d32336a0bc152f36b64d1e45b6503683cdc238250a8472d'}

def transcribe(state,db,artifact_id,allowed,*,known_at=None):
    import sound_similarity as sim
    # Apply known-at to the original reference rather than treating this new interpretation as historical knowledge.
    sw.read_item(state,artifact_id,allowed_sources=allowed,known_at=known_at)
    item,sample,pcm=sim.resolve(state,artifact_id,allowed)
    sw.read_item(state,item['artifactId'],allowed_sources=allowed,known_at=known_at)
    parent=item['artifactId'];src=item['source'];span=item['interval']
    data=pcm.tobytes()
    if not data:raise ValueError('empty retained reference')
    if any(hashlib.sha256((MODEL/key).read_bytes()).hexdigest()!=sha for key,sha in EXPECTED.items()):raise ValueError('unexpected Moonshine model')
    model_id=sw._sha(EXPECTED);rid=sw._sha(['retained-moonshine-v2-tiny',model_id,parent])
    # The existing decoder's same ordered session and canonical hash-checked input envelope.
    sys.path.insert(0,str(STAGE.parents[1]/'src'))
    from housebot.runtime.observation import pcm_observation
    sid=str(uuid.uuid4());packets=[dict(action='start',session=sid)];ids=[]
    for part,i in enumerate(range(0,len(data),3200)):
        chunk=data[i:i+3200];lo=i//2;hi=lo+len(chunk)//2
        obs=pcm_observation(src,src+':retained:'+parent,parent,lo,hi,16000,
          source_domain_id=parent+':retained-clip-sample-offset',arrival_ns=time.monotonic_ns(),arrival_domain_id='retained-transcription-host-monotonic',
          evidence_id='sha256:'+hashlib.sha256(chunk).hexdigest(),quality={'sourceArtifactId':parent,'originalSampleOffset':lo,'replay':True})
        ids.append(obs['observationId']);packets.append(dict(action='chunk',session=sid,part=part,samples=base64.b64encode(chunk).decode(),observation=obs))
    packets.append(dict(action='finish',session=sid,part=len(ids),bytes=len(data)))
    env={**os.environ,'PYTHONPATH':str(STAGE/'moonshine'/'runtime')+os.pathsep+os.environ.get('PYTHONPATH',''),'OMP_NUM_THREADS':'1'}
    flags=(getattr(subprocess,'CREATE_NO_WINDOW',0)|getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)) if os.name=='nt' else 0
    began=time.perf_counter();p=subprocess.run([sys.executable,'-B',str(STAGE/'moonshine_shadow_worker.py'),str(MODEL)],input=''.join(json.dumps(m,separators=(',',':'))+'\n' for m in packets).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,creationflags=flags,timeout=170)
    wall=(time.perf_counter()-began)*1000
    if p.returncode:raise RuntimeError('local decoder did not complete')
    rows=[json.loads(x) for x in p.stdout.decode().splitlines() if x.strip()]
    if len(rows)!=len(packets)+1 or rows[0].get('ready') is not True or any('error'in r for r in rows):raise RuntimeError('invalid decoder receipt')
    final=rows[-1];proof=final.get('source') or {};text=final.get('text')
    if final.get('final') is not True or final.get('bytes')!=len(data) or proof.get('observationIds')!=ids or proof.get('sampleStart')!=0 or proof.get('sampleEnd')!=sample.count or not isinstance(text,str):raise RuntimeError('decoder sample receipt mismatch')
    basis='Local automatic speech recognition on exact retained microphone samples; interpretation may be wrong. No speaker or physical source is identified.'
    payload=dict(model='Moonshine v2 Tiny Streaming English',modelManifestSha256=model_id,sampleSha256=hashlib.sha256(data).hexdigest(),sampleCount=sample.count,sampleRate=16000,sourceObservationIds=ids,text=text,basis=basis)
    req=sw.envelope('speech-transcript',rid,[src],span['endAt'],interval=span)
    with sw.connection(state,True) as c:
        artifact=sw.add(c,req,'speech-transcript','moonshine',payload,source=src,parents=[parent],interval=span,observed_at=span['endAt'],basis=basis)
        req['observations']=[sw.compact(artifact)];req['evidenceIds']=artifact['evidenceIds'];sw.finish(c,req,basis)
    if db:sw._new_evidence(db,state,[artifact],allowed)
    return dict(status='ok',sources=[src],source=src,sourceArtifactId=parent,artifactId=artifact['artifactId'],senseRequestId=rid,evidenceIds=artifact['evidenceIds'],interval=span,recordedAt=artifact['recordedAt'],model=payload['model'],modelManifestSha256=model_id,sampleCount=sample.count,sampleRate=16000,transcript=text,basis=basis,wallMs=round(wall,3),decoderMs=round(sum(r.get('nativeWallMs',0) for r in rows),3),newObservation=False)
