"""Read the measurement metadata behind a filed plot. No access to pixels or audio."""
from pathlib import Path
from contextlib import closing
import hashlib,json,os,sqlite3
import knowledge_ledger as k
from claim_artifacts import grants

def rendered_only(m):
    """Recognize measurements rendered by the graph service, never a camera."""
    f=m.get('frame')or m
    views=f.get('views')or[f]
    return not f.get('audioCoverage') and all(
        isinstance(v.get('sha256'),str) and len(v['sha256'])==64 and
        v.get('frameVersion')=='graph:'+v['sha256']for v in views)

def verified(c,keys,allowed=None,*,presentations=None):
    try:
        return plots(c,keys,allowed,presentations=presentations)
    except (OSError,sqlite3.Error,TypeError,KeyError,ValueError):
        # A temporarily unavailable descriptor must not erase the original
        # assertion or convert a published plot to a microphone observation.
        return None
def plots(c,keys,allowed=None,*,presentations=None):
    if not keys:return {}
    permitted=grants() if allowed is None else set(allowed)
    state=Path(os.environ.get('HOUSEBOT_STATE',''))
    if not permitted or not state.is_absolute():return {}
    path=state/'sensory-workspace/references.sqlite'
    if not path.is_file():return {}
    ids=sorted(set(keys));result={}
    records=c.execute("""select id,source_id,receipt_sha,metadata,observed_at,recorded_at from evidence
     where id in (select value from json_each(?)) and source_kind='sensory-artifact'
     and json_extract(metadata,'$.kind')='graph'""",(json.dumps(ids),)).fetchall()
    if not records:return {}
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.25)) as db:
        db.execute('pragma query_only=on')
        for r in records:
            m=json.loads(r['metadata']);src=m.get('source')
            if not src or src not in permitted or m.get('sources')!=[src] or m.get('artifactId')!=r['source_id']:continue
            row=db.execute('select doc,sha from artifacts where id=?',(r['source_id'],)).fetchone()
            if not row or hashlib.sha256(row[0].encode()).hexdigest()!=row[1]:continue
            doc=json.loads(row[0]);body={a:b for a,b in doc.items()if a!='evidenceIds'}
            if k.digest(body)!=r['receipt_sha']or k.digest(['sensory-artifact',r['source_id'],r['receipt_sha']])!=r['id']:continue
            if doc.get('kind')!='graph' or doc.get('source')!=src or doc.get('sources')!=[src] or r['id']not in doc.get('evidenceIds',[]):continue
            if doc['artifactId']!=r['source_id']or doc['senseRequestId']!=m['senseRequestId']:continue
            if doc['interval']!=m['interval']or k.stamp(doc['observedAt'])!=r['observed_at']or k.stamp(doc['recordedAt'])!=r['recorded_at']:continue
            spec=doc['payload'].get('graph')or{}
            # The graph service registers audio_* as an explicit metric family.
            if not str(spec.get('metric','')).startswith('audio_')or spec.get('status')!='ok':continue
            if spec.get('source')!=src or spec.get('sources')!=[src]:continue
            if doc['interval']!={'startAt':spec.get('startAt'),'endAt':spec.get('endAt')}:continue
            if k.stamp(spec['endAt'])!=r['observed_at']or k.stamp(spec['startAt'])>=r['observed_at']:continue
            if any(type(spec.get(f))is not int for f in ('bins','coveredBins','records')):continue
            if not 0<=spec['coveredBins']<=spec['bins'] or not spec['bins']:continue
            result[r['id']]={a:spec[a]for a in ('metric','source','units','startAt','endAt','bins','coveredBins','binSeconds','records','axes','plot') if a in spec}
            if presentations is not None:
                frame=doc['payload'].get('view')or{}
                if rendered_only(frame) and frame.get('source')==src and frame.get('observedAt')==doc['observedAt']:
                    presentations[r['id']]=(src,frame['observedAt'],frame['sha256'])
            measurement=measured(spec.get('audioSupport'),src,doc.get('derivedFrom',[]))
            view=result[r['id']]
            if measurement is not None:view['audioSupport']=measurement
            else:view['selectionStatus']='unverified'if 'audioSupport'in spec else 'no sample identity stored'
    return result

def measured(selection,source,parents=()):
    """Preserve explicitly attested sample support without estimating missing fields."""
    if not isinstance(selection,dict)or selection.get('source')!=source:return None
    x=selection
    if x.get('algorithm')!='measured-pcm-bins-v1':return None
    for name in ('sampleRate','sampleCount','continuousRuns','sourceWindows','cadenceOnlyJoins'):
        if type(x.get(name))is not int or x[name]<0:return None
    if not x['sampleRate']or bool(x['sampleCount'])!=bool(x['continuousRuns']):return None
    for name in ('selectionSha256','pcmSha256'):
        value=x.get(name)
        if not isinstance(value,str)or len(value)!=64 or any(c not in '0123456789abcdef'for c in value):return None
    y={k:x[k]for k in ('algorithm','source','sampleRate','sampleCount','selectionSha256','pcmSha256',
       'continuousRuns','sourceWindows','cadenceOnlyJoins','gapSeconds','longestGapSeconds','nominalOverlapSeconds',
       'sampleDurationSeconds','transformSamples','transformHop','frequencySpacingHz','transforms',
       'window','powerBasis','averaging','analyzedFrequencyLimitsHz')if k in x}
    if x['sampleCount']:
        for k0 in ('firstSampleNs','endExclusiveNs'):
            value=x.get(k0)
            if not str(value).isdigit():return None
            y[k0]=str(value)
        if int(y['endExclusiveNs'])<=int(y['firstSampleNs']):return None
    lookup=x.get('sampleLookup')or{}
    if lookup.get('kind')=='samples'and lookup.get('sources')==[source]and isinstance(lookup.get('timeRange'),dict):
        y['sampleLookup']={k:lookup[k] for k in ('kind','sources','timeRange')}
    clips=x.get('originalClips')or[]
    if clips and all(isinstance(clip,dict) and clip.get('format')=='original' and clip.get('artifactId')in parents for clip in clips):
        y['originalClips']=[dict(artifactId=clip['artifactId'],format='original')for clip in clips]
    return y


def unique_selection(x):
    y=x.get('audioSupport')
    if not y or not y.get('sampleCount'):return None
    return y['source'],y['selectionSha256'],y['pcmSha256'],y['sampleRate'],y['sampleCount']


def summary(items):
    if not items:return None
    groups=set();used=set();measured_count=0
    for plot in items:
        groups.add((plot['source'],plot['startAt'],plot['endAt']))
        selection=unique_selection(plot)
        if selection is not None:
            used.add(selection);measured_count+=1
    return dict(plots=len(items),requestedWindows=len(groups),
        verifiedSampleSelections=len(used),reusedSelections=measured_count-len(used),
        withoutSampleIdentity=len(items)-measured_count,
        basis='The same sample selection can produce several plots. Different selections can still overlap. Count graph bins as bins with contributions only. Plot bounds describe analysis, not a listening result or event duration.')


def cited_views(meta,presentations):
    """Compare observed graph frames to verified plots on this one assertion."""
    if not presentations or not rendered_only(meta):return None
    view=meta.get('frame')or meta
    inputs=view.get('views')or[view]
    links=[]
    for i,m in enumerate(inputs):
        key=(m.get('source'),m.get('observedAt'),m.get('sha256'))
        candidates=[ident for ident,known in presentations.items()if known==key]
        if len(candidates)==1:links.append(dict(inputIndex=i,evidenceId=candidates[0]))
    if not links:return None
    return dict(views=len(inputs),matches=links,
        basis='Exact rendered image digest, source and observation time in this claim. A reading of a chart uses its measurements again.')
