"""Opaque native PCM references; index registration is metadata-only, replay validates bytes."""
import heapq,itertools,time
from pathlib import Path
import sensory_workspace as sw
import sensor_archive as archive
from microphone_registry import source_ids
from question_evidence import stamp

def _register(store,src,t,meta,allowed):
    sw._scope([src],allowed)
    # A frame keeps its original transport receipt and source clock; do not project another clock.
    m={**meta,'sourceId':src,'archiveTime':t}
    iv={'startAt':m['startAt'],'endAt':m['endAt']}
    rid=sw._sha(['native-audio-observation-v1',src,m])
    request=sw.envelope('sense_history',rid,[src],m['observedAt'],interval=iv)
    with sw.connection(store,True) as db:
        item=sw.add(db,request,'audio-native','capture',{'native':m},source=src,interval=iv,
                    sampleRate=m['sampleRate'],channels=m['channels'],sampleCount=m['sampleCount'],
                    sampleFormat=m['sampleFormat'],layout=m['layout'],sampleSha256=m['sha256'],
                    captureClock=m.get('captureClock'),basis='Exact retained native PCM; clock synchronization and position not inferred.')
        request['observations']=[sw.compact(item)];request['evidenceIds']=item['evidenceIds']
        sw.finish(db,request,'Immutable native microphone descriptor; raw bytes remain in local archive.')
    return {'artifactId':item['artifactId'],'senseRequestId':rid,'kind':'audio-native','source':src,'metadata':m,'evidenceIds':item['evidenceIds']}

def query(state,store,sources,start,end,allowed,offset=0,limit=32,known=None):
    sw._scope(sources,allowed)
    if not sources or any(s not in source_ids(state) for s in sources):raise ValueError('Select registered microphone sources')
    if not 1<=limit<=64:raise ValueError('Select native PCM page limit 1..64')
    known=time.time() if known is None else known
    if end>known+.001:raise ValueError('Native interval must end at or before knowledge time')
    def per_source(src):
        for t,m in archive.metadata(state,src,start,end,'audio-native'):
            yield t,src,m
    merged=heapq.merge(*(per_source(src) for src in sources),key=lambda x:(x[0],x[1]))
    # Never read a media BLOB merely to produce a reference page.
    selected=list(itertools.islice(merged,offset,offset+limit+1))
    result=[_register(store,src,t,m,allowed) for t,src,m in selected[:limit]]
    return {'status':'ok' if result else 'unavailable','kind':'native-samples','newObservation':False,
            'sources':list(sources),'offset':offset,'result':result,'hasMore':len(selected)>limit,
            'basis':'Native sample-counter evidence; receiver UTC index is not synchronized capture timing. Bytes verified on retrieval.'}

def resolve(state,artifact_id,allowed,*,store=None):
    """Trusted in-process resolver only. Returns bytes to internal calibration, never an LLM tool response."""
    with sw.connection(store or state) as db:item=sw._artifact(db,artifact_id,allowed)
    if item.get('kind')!='audio-native':raise ValueError('Not a native PCM artifact')
    src=item['source'];sw._scope([src],allowed)
    m=item['payload']['native'];t=m['archiveTime'];sha=m['sha256']
    rows=[(actual,meta,pcm) for actual,meta,pcm in archive.archived(state,src,t-.000002,t+.000002,'audio-native')
          if abs(actual-t)<.000002 and meta.get('sha256')==sha and meta.get('captureClock')==m.get('captureClock')]
    if len(rows)!=1:raise ValueError('Exact native PCM unavailable or expired')
    _,meta,pcm=rows[0]
    if any(meta.get(k)!=m.get(k) for k in ('source','sampleRate','channels','sampleCount','sampleFormat','layout','startAt','endAt')):raise ValueError('Native descriptor mismatch')
    return {'artifactId':artifact_id,'kind':'audio-native','metadata':m,'payload':pcm}
