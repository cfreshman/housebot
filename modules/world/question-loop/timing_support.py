"""Display submitted samples covered by a timing estimate without asserting an event."""
import math
from question_evidence import canonical, digest
from video_clocks import decision_timeline, receiver_bounds


def support(frame,answer):
    result={'occurrenceAssessedByTiming':False,
            'basis':'Temporal grounding always estimates a span. Its score estimates overlap with a reference interval. Event presence requires separate evidence over these same images.'}
    views=frame.get('views')
    timeline=frame.get('videoTimeline')
    if not views or not timeline:return result
    try:
        samples=decision_timeline(views)
        for key in ('firstObservedAt','lastObservedAt','modelTimeBasis','frameTimesSeconds','receiverOffsetsSeconds'):
            if samples[key]!=timeline[key]:return result
        names={v['source'] for v in views}
        if len(names)!=1:return result
        start,end=answer['segmentSeconds']
        if not (math.isfinite(start) and math.isfinite(end) and 0<=start<=end):return result
        clock=receiver_bounds(timeline,[start,end])
        if any(answer.get(key)!=val for key,val in clock.items() if key!='receiverEstimateBasis'):return result
        inside=[i for i,t in enumerate(samples['frameTimesSeconds']) if start<=t<=end]
        result.update(source=views[0]['source'],submittedFrames=len(views),
                      submittedViewIndexesInEstimate=inside,indexBasis='Zero-based frame.views at or between the estimated endpoints. Each records one instant. Unsampled activity remains unknown.')
        if inside:
            result.update(firstIncludedArrival=views[inside[0]]['observedAt'],
                          lastIncludedArrival=views[inside[-1]]['observedAt'])
    except (KeyError,ValueError,ArithmeticError,IndexError,AttributeError,TypeError):
        pass
    return result


def for_answers(frame,answers):
    items={key:support(frame,a) for key,a in answers.items() if a.get('type')=='temporal_grounding'}
    return {'timingByQuestion':items} if items else {}


def for_page(rows):
    items={}
    for eid,r in rows:
        if (r.get('answer') or {}).get('type')!='temporal_grounding':continue
        if digest(canonical({key:v for key,v in r.items() if key!='receivedAt'}).encode())!=eid:continue
        items[eid]=support(r['frame'],r['answer'])
    return {'timingByEvidenceId':items} if items else {}
