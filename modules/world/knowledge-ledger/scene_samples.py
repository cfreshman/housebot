"""Compact evidence for the actual delivered audio on a single visible page.

Use only already visible receipts. Matching request times do not prove shared
samples. No match does not imply independent observations.
"""
from pathlib import Path
import sys


from functools import lru_cache


@lru_cache(maxsize=1)
def _lineage_api():
    q=str(Path(__file__).resolve().parents[1]/'question-loop-stage')
    if q not in sys.path:
        sys.path.append(q)
    from sample_lineage import recorded,common_samples
    return recorded,common_samples


def _delivered(record, coverage):
    packages=record.get('modelInputPackages') or []
    audio=[p for p in packages if p.get('mediaType')=='audio/wav']
    if not audio:
        return False
    if len(audio)==1 and audio[0].get('sha256')==coverage.get('sha256') and coverage.get('sha256'):
        return True
    pos=0
    for p in audio:
        if (p.get('startSample')!=pos or type(p.get('endSampleExclusive')) is not int
                or p['endSampleExclusive']<=pos or p.get('sampleRate')!=coverage.get('sampleRate')
                or not p.get('sha256') or p.get('source')!=coverage.get('source')):
            return False
        pos=p['endSampleExclusive']
    return pos==coverage['sampleCount']


def recording_reference(record):
    """Resolve sample coordinates in already-authorized full scene metadata."""
    recorded,_=_lineage_api()
    try:
        coverage=(record.get('frame') or {}).get('audioCoverage') or {}
        return recorded(coverage) if coverage.get('stitchVersion') and _delivered(record,coverage) else None
    except (ValueError,AttributeError,KeyError,TypeError,IndexError,OverflowError):
        return None


def compare_recordings(left_record,right_record):
    """A witnessed overlap or None for unknown. Both inputs are full scene metadata.

    Use only records already visible at the caller's as-of and knowledge bounds.
    Page order and the time at which a model finished have no effect. Ranges
    are half-open offsets into the actual WAV delivered for each record.
    No new evidence is retrieved. No shared window cannot prove independence.
    """
    _,compare=_lineage_api()
    left=recording_reference(left_record)
    right=recording_reference(right_record)
    if left is None or right is None:return None
    a=left_record['frame']['audioCoverage']
    b=right_record['frame']['audioCoverage']
    if a.get('source')!=b.get('source') or a.get('sampleRate')!=b.get('sampleRate'):return None
    try:match=compare(left,right)
    except ValueError:return None
    if not match:return None
    return {**match,'sampleRate':a['sampleRate'],'source':a['source'],
            'sharedSeconds':match['sharedSamples']/a['sampleRate']}


class RecordingIndex:
    """Request-local index of already authorized PCM references, with no media or text."""
    def __init__(self,records):
        self.refs=[]
        self.groups={}
        for i,r in enumerate(records):
            ref=recording_reference(r)
            if ref is None:continue
            c=r['frame']['audioCoverage']
            pos=len(self.refs)
            self.refs.append((i,ref))
            for t,sha,_ in ref.anchors:
                key=(c['source'],c['sampleRate'],t,sha)
                self.groups.setdefault(key,[]).append(pos)

    def matches(self,record):
        """Positive intersections in original order. No match is inconclusive."""
        if not self.refs:return
        other=recording_reference(record)
        if other is None:return
        c=record['frame']['audioCoverage']
        candidates=set()
        for t,sha,_ in other.anchors:
            key=(c['source'],c['sampleRate'],t,sha)
            candidates.update(self.groups.get(key,()))
        _,compare=_lineage_api()
        for pos in sorted(candidates):
            i,ref=self.refs[pos]
            try:match=compare(ref,other)
            except ValueError:continue
            if match:
                yield i,{**match,'source':c['source'],'sampleRate':c['sampleRate'],
                         'sharedSeconds':match['sharedSamples']/c['sampleRate']}

    def overlaps(self,record):
        return next(self.matches(record),None) is not None


def media_summary(record):
    """Report the submitted camera samples separately from generated claims."""
    frame=record.get('frame') or {}
    views=frame.get('views') or []
    packages=record.get('modelInputPackages') or []
    if not views or not packages:return {}
    coverage=frame.get('audioCoverage') or {}
    source=None
    if coverage.get('sampleCount'):
        if not _delivered(record,coverage):return {}
        source=coverage.get('source')
        if not isinstance(source,str):return {}
    cameras={};indexes=[]
    for package in packages:
        if package.get('mediaType')=='audio/wav':
            if not source or package.get('source')!=source:return {}
            continue
        if package.get('mediaType') not in ('image/jpeg','video/x-matroska'):return {}
        ids=package.get('viewIndexes')
        label=package.get('source')
        if not isinstance(label,str) or not ids:return {}
        if any(type(i) is not int or i<0 or i>=len(views) or views[i].get('source')!=label for i in ids):return {}
        if [views[i].get('sha256') for i in ids]!=package.get('frameSha256s'):return {}
        cameras[label]=cameras.get(label,0)+len(ids)
        indexes.extend(ids)
    if sorted(indexes)!=list(range(len(views))):return {}
    names=', '.join(s+' ('+str(v)+(' frames)' if v!=1 else ' frame)') for s,v in cameras.items())
    result={'inputBasis':'Housebot supplied pictures from '+names+'.','cameraInputFrameCounts':cameras}
    if source:
        result['inputBasis']+=' Sound came through the independent '+source+' input. No physical sound location or synchronized camera exposure was measured.'
        result['audioInputSource']=source
    return result


def microphone_scope(record):
    """Report the actual delivered PCM once, independently of any model attribution."""
    coverage=(record.get('frame') or {}).get('audioCoverage')
    if not coverage or not coverage.get('sampleCount'):
        return None
    count,rate=coverage['sampleCount'],coverage.get('sampleRate')
    compact={'status':coverage.get('status'),'sampleCount':count,'sampleRate':rate,
             'timeBasis':'nominal callback clock, end exclusive'}
    if type(rate) is int and rate>0 and type(count) is int and count>0:
        compact['deliveredSeconds']=count/rate
    requested=(record['frame'].get('requestedRange') or {}).get('durationSeconds')
    if type(requested) in (int,float):
        compact['requestedSeconds']=round(requested,6)
    compact.update(source=coverage.get('source'),firstAt=coverage.get('actualStartAt'),
                   endExclusive=coverage.get('actualEndAt'),soundLocation='unknown')
    for key in ('gaps','otherRunsNotReturned'):
        if coverage.get(key):
            compact[key]=coverage[key]
    frame_mode=record.get('requestMode')
    if frame_mode:compact['requestMode']=frame_mode
    ext=coverage.get('tailExtension') or {}
    if ext.get('addedSamples'):
        compact['endRecovery']={'addedSamples':ext['addedSamples'],'priorEndAt':ext.get('priorEndAt')}
    if record.get('viewCount'):
        compact['association']='Independent microphone. Camera attribution and physical synchronization are unverified.'
    if record.get('sourceGrouping'):
        compact['grouping']=record['sourceGrouping']
    return compact


def attach_audio(page, records):
    """Add sample counts and only directly witnessed overlaps between page rows."""
    from audio_parts import identical_parts
    records=list(records)
    references=[]
    by_window={}
    for i,(row,record) in enumerate(zip(page,records)):
        # Keep measured source scope separate from the stored model text.
        if record.get('viewCount'):
            merged={**media_summary(record),**row}
            row.clear()
            row.update(merged)
        if type(record.get('complete')) is bool:
            row['descriptionComplete']=record['complete']
            if not record['complete'] and record.get('segments'):
                row['unfinishedSegmentIndices']=[j for j,s in enumerate(record['segments'])
                                                  if s.get('complete') is False]
        coverage=(record.get('frame') or {}).get('audioCoverage')
        if not coverage or not coverage.get('sampleCount'):
            continue
        compact=microphone_scope(record)
        row['audioCoverage']=compact
        if not coverage.get('stitchVersion'):
            compact['sampleLineage']='legacy, overlap unknown'
            continue
        _,compare=_lineage_api()
        ref=recording_reference(record)
        if ref is None:
            compact['sampleLineage']='unverified'
            continue
        compact['sampleLineage']=coverage['stitchVersion']
        if ref.cadence_only:
            compact['cadenceOnlyJoins']=ref.cadence_only
        peers=set()
        for t,sha,_ in ref.anchors:
            peers.update(by_window.get((t,sha),()))
        for prior in sorted(peers):
            j,other=references[prior]
            try:
                overlap=compare(ref,other)
            except ValueError:
                compact['sampleLineage']='inconsistent shared offsets'
                continue
            if not overlap:
                continue
            same=identical_parts(record,records[j],overlap)
            compact.setdefault('sharedOnPage',[]).append({
                **({'identicalWavInputs':same} if same else {}),
                'otherEvidenceId':page[j]['evidenceId'],'sharedSamples':overlap['sharedSamples'],
                'sampleRangesHere':overlap['leftRanges'],'sampleRangesThere':overlap['rightRanges'],
                'note':'Both inputs contain these samples. Range ends are exclusive.'})
        for t,sha,_ in ref.anchors:
            by_window.setdefault((t,sha),[]).append(len(references))
        references.append((i,ref))
