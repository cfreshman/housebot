"""Relate the selected image measurements, separately from their interpretation."""
from pathlib import Path
import math
import sqlite3
from decision_views import parent_region, selected_view


def _same_presentation(a,b):
    first=selected_view(a,None)
    other=selected_view(b,None)
    if not first or not other:return False
    if a['question'].get('imageIndex',0)!=b['question'].get('imageIndex',0):return False
    fields=('source','observedAt','sha256','parentSha256','width','height','frameVersion','region')
    return (all(first.get(key)==other.get(key) for key in fields)
            and all(first.get(key)for key in ('source','observedAt','sha256','width','height')))


def recognition(state, decision_id, record, allowed, databases):
    """Only a unique existing choice in the exact original measurement group.

    Do not use a similar label, request time, nearby frame or newer opinion as
    a replacement. Optional attribution may be unavailable for older receipts.
    """
    q=record['question']
    if state is None or q.get('attribute')!='Visible extent' or q.get('type')!='box':
        return None
    import sensory_workspace as sw
    from spatial_ray_search import decision_record
    matches=[]
    try:
        with sw.connection(Path(state))as c:
            item=sw._artifact(c,decision_id,allowed)
            if item['kind']!='box' or item['payload']['decisionEvidenceId']!=decision_id:return None
            group=sw._request(c,item['senseRequestId'],allowed)
            if item['artifactId']not in group['artifactIds']:return None
            for key in group['artifactIds']:
                other=sw._artifact(c,key,allowed)
                if other['kind']!='choice' or other['senseRequestId']!=group['senseRequestId']:continue
                i=other['payload']['decisionEvidenceId']
                doc=decision_record(i,databases)
                question,answer=doc['question'],doc['answer']
                if not (question.get('attribute')=='Recognition and visible support'
                        and question.get('subject')==q.get('subject') and question.get('type')=='choice'
                        and answer.get('type')=='choice' and doc.get('model')==record.get('model')
                        and _same_presentation(record,doc)):continue
                label=answer['value'];probs=answer['probabilities']
                if label not in question['criteria'] or label not in probs:continue
                confidence=probs[label]
                if type(confidence)not in(int,float) or not 0<=confidence<=1:continue
                matches.append(dict(value=label,choiceProbability=round(confidence,5),decisionEvidenceId=i))
    except (OSError,KeyError,ValueError,TypeError,AttributeError,sqlite3.Error,IndexError):
        return None
    return matches[0] if len(matches)==1 else None


def _axis(a,b,c,d,names):
    if b<c:return dict(first=names[0],gapPx=round(c-b,5))
    if d<a:return dict(first=names[1],gapPx=round(a-d,5))
    if b==c or d==a:return dict(first='edges-meet',gapPx=0.)
    if a==c and b==d:name='equal'
    elif a>=c and b<=d:name='within'
    elif c>=a and d<=b:name='contains'
    else:name='overlaps'
    return dict(first=name,overlapPx=round(min(b,d)-max(a,c),5))


def relation(records, size):
    """Use unrounded continuous predicted edges on the common parent raster."""
    boxes=[]
    for record in records:
        v=selected_view(record,None)
        u=parent_region(record,v)
        if u is None or len(u)!=4 or not all(math.isfinite(x)and 0<=x<=1 for x in u):return None
        boxes.append(tuple(x*y for x,y in zip(u,list(size)*2)))
    (x,y,r,b),(u,v,w,z)=boxes
    axes=[_axis(x,r,u,w,('left','right')),_axis(y,b,v,z,('above','below'))]
    return dict(horizontal=axes[0],vertical=axes[1],
        gapPx=round(math.hypot(*(max(0.,a-d,c-b0)for a,b0,c,d in ((x,r,u,w),(y,b,v,z)))),5),
        basis='First observation relative to second. Unrounded predicted image edges before converting to touched pixels. No physical distance, support or contact inferred.')
