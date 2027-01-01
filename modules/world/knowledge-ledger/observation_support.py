"""Describe support for a set of receipts without counting model calls as events."""
from collections import defaultdict
import json

from knowledge_ledger import iso
from proposal_context import samples,timestamp
from evidence_acoustics import inspect as acoustic_view


def interval(a,b):
    return {'firstAt':iso(a/1_000_000),'lastAt':iso(b/1_000_000),
            'seconds':(b-a)/1_000_000}


def support_summary(rows):
    by_source=defaultdict(list)
    unique={row['id']:row for row in rows}
    digests=defaultdict(set)
    audio_rows=defaultdict(set)
    frames=defaultdict(set)
    sample_bounds=set()
    markers=defaultdict(set)
    acoustic_citations={};graphs=0;plotted=0
    from recorded_plots import rendered_only
    for ident,row in unique.items():
        meta=json.loads(row['metadata'] or '{}')
        if meta.get('kind')=='graph'and meta.get('artifactId'):
            graphs+=1;continue
        if rendered_only(meta):
            plotted+=1;continue
        frame=meta.get('frame') or meta
        audio=frame.get('audioCoverage') or {}
        if audio and 'source_kind'in row.keys() and row['source_kind']=='local-scene-description':
            acoustic_citations[ident]=meta
        views=frame.get('views') or ([] if audio else [frame])
        q=meta.get('question')
        selected=q.get('imageIndex') if isinstance(q,dict) else None
        if type(selected) is int and 0<=selected<len(views):
            views=[views[selected]]
        for v in views:
            if not isinstance(v,dict) or not v.get('source'):
                continue
            parent=v.get('parentSha256') or (v.get('sha256') if not v.get('region') else None)
            if parent:
                when=timestamp(v.get('observedAt') or row['observed_at'])
                frames[v['source']].add((round(when*1_000_000),parent))
        measured=acoustic_view(row,meta)
        if measured:
            spans=[(measured['source'],timestamp(measured['startAt']),timestamp(measured['endAt']))]
            if measured.get('marker'):
                markers[measured['source']].add(ident)
        else:spans=samples(row,metadata=meta)
        for source,start,end in spans:
            # UTC observation timestamps are stored to microseconds. Subtract
            # integer timestamps to avoid cumulative floating point drift.
            a,b=round(start*1_000_000),round(end*1_000_000)
            sample_bounds.add((a,b))
            if not isinstance(source,str) or not source:
                continue
            by_source[source].append((a,b,ident))
            if b>a and audio:
                audio_rows[source].add(ident)
                if audio.get('sha256'):
                    digests[source].add((audio['sha256'],a,b))
    summaries=[]
    for source,ranges in sorted(by_source.items()):
        out={'source':source,'receipts':len({ident for a,b,ident in ranges})}
        instants=sorted({a for a,b,ident in ranges if a==b})
        if instants:
            out['distinctInstantTimes']=len(instants)
            out['firstInstantAt']=iso(instants[0]/1_000_000)
            out['lastInstantAt']=iso(instants[-1]/1_000_000)
            if frames[source]:
                out['identifiedParentFrames']=len(frames[source])
            if len(instants)>1:
                out['largestSampleSeparationSeconds']=max(b-a for a,b in zip(instants,instants[1:]))/1_000_000
        intervals=sorted((a,b) for a,b,_ in ranges if b>a)
        if intervals:
            merged=[]
            for a,b in intervals:
                if merged and a<=merged[-1][1]:
                    merged[-1][1]=max(merged[-1][1],b)
                else:
                    merged.append([a,b])
            microseconds=sum(b-a for a,b in merged)
            gaps=[(left[1],right[0]) for left,right in zip(merged,merged[1:])]
            out.update(intervalCount=len(merged),coveredSeconds=microseconds/1_000_000,
                       gapCount=len(gaps),gapSeconds=sum(b-a for a,b in gaps)/1_000_000,
                       repeatedSeconds=(sum(b-a for a,b in intervals)-microseconds)/1_000_000)
            if gaps:
                out['largestGap']=interval(*max(gaps,key=lambda span:span[1]-span[0]))
            if markers[source]:
                out['acousticMarkerReceipts']=len(markers[source])
            if audio_rows[source]:
                out['audioReceipts']=len(audio_rows[source])
                out['distinctHashedAudioWindows']=len(digests[source])
        summaries.append(out)
    from cited_sound import shared_sound
    dependency=shared_sound(acoustic_citations)
    derived={'plotReceipts':graphs,'judgmentsOfPlots':plotted,
             'plotNote':'Derived charts and judgments on those charts do not add raw microphone or camera samples.'}if graphs or plotted else {}
    return {**derived,**({'sharedSound':dependency} if dependency else {}),'receipts':len(unique),'sources':summaries,'distinctTimeBounds':len(sample_bounds),
            'firstSampleAt':iso(min(a for a,b in sample_bounds)/1_000_000) if sample_bounds else None,
            'lastSampleAt':iso(max(b for a,b in sample_bounds)/1_000_000) if sample_bounds else None,
            'basis':'Recorded windows per source. Overlap counts once. Sample times do not establish independence or event duration.'}


def claim_support(c, claims):
    ids={e['id'] for a in claims if 'correction' not in a for e in a.get('evidence',[])}
    if not ids:
        return None
    rows=c.execute("""SELECT id,observed_at,metadata,source_kind FROM evidence
        WHERE id IN (SELECT value FROM json_each(?)) ORDER BY observed_at,id""",
        (json.dumps(sorted(ids)),)).fetchall()
    summary=support_summary(rows)
    if len(rows)>1:
        from open_questions import evidence_methods
        summary['citedMethods']=evidence_methods(rows)
    return summary
