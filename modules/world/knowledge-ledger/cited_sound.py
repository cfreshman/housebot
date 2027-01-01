"""Sample reuse within an already selected list of cited descriptions.

Uses the same delivery and lineage checks as a scene history page. No media
retrieval or approximate acoustic matching. Different channels stay separate.
"""
from collections import defaultdict
from scene_samples import RecordingIndex


def _union(intervals):
    stop=total=0
    for left,right in sorted(intervals):
        total+=max(0,right-max(stop,left))
        stop=max(stop,right)
    return total


def shared_sound(citations,*,details=False):
    if len(citations)<2:return None
    # Stable order makes the attribution of covered samples reproducible.
    records=sorted(((ident,m)for ident,m in citations.items()
                    if isinstance((m.get('frame')or{}).get('audioCoverage'),dict)),
                   key=lambda x:(str(x[1]['frame']['audioCoverage'].get('actualStartAt')or''),x[0]))
    index=RecordingIndex(m for _,m in records)
    if len(index.refs)<2:return None
    groups=defaultdict(list)
    for i,ref in index.refs:
        ac=records[i][1]['frame']['audioCoverage']
        groups[(ac['source'],ac['sampleRate'])].append(i)
    reports=[]
    for (source,rate),indexes in groups.items():
        if len(indexes)<2:continue
        used=total=count=0;pairs=[]
        for i in indexes:
            ident,meta=records[i];ac=meta['frame']['audioCoverage']
            total+=ac['sampleCount']
            covered=[]
            for j,match in index.matches(meta):
                if j>=i:continue
                covered.extend(match['rightRanges'])
                count+=1
                if details:
                    pairs.append(dict(firstEvidenceId=records[j][0],secondEvidenceId=ident,
                        sharedSamples=match['sharedSamples'],firstRanges=match['leftRanges'],
                        secondRanges=match['rightRanges'],cadenceOnlyJoins=match['cadenceOnlyJoins']))
            used+=_union(covered)
        if used:
            report=dict(source=source,sampleRate=rate,checkedInputs=len(indexes),
                submittedSamples=total,reusedSamplesAtLeast=used,sharedPairs=count)
            if details:report['pairs']=pairs
            reports.append(report)
    if not reports:return None
    return dict(groups=reports,basis='Matching original windows and sample offsets in the cited model inputs. Repeated samples count once per later input. Other samples may still be related. No event count or independence inferred.')
