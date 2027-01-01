"""Measured visual samples presented to a specialist. No claim about decoder attention."""
from datetime import datetime


def camera_spans(views, indexes):
    groups={}
    for i in sorted(indexes):
        v=views[i];source=v['source']
        groups.setdefault(source,[]).append(v)
    result=[]
    for source,group in groups.items():
        first=group[0]['observedAt']
        last=group[-1]['observedAt']
        def stamp(t):
            value=datetime.fromisoformat(t.replace('Z','+00:00'))
            if value.tzinfo is None:raise ValueError('receiver timestamp requires offset')
            return value
        result.append(dict(source=source,submittedFrames=len(group),
                           firstReceivedAt=first,lastReceivedAt=last,
                           receiverSpanSeconds=(stamp(last)-stamp(first)).total_seconds()))
    return result


def camera_label(span,offsets):
    """Use the submitted frame count and receiver samples, not the nominal clip duration."""
    import json
    n=span['submittedFrames']
    if n!=len(offsets):raise ValueError('frame count mismatch')
    when=span['firstReceivedAt']
    if n>1:when+=' to '+span['lastReceivedAt']
    return ('Camera '+span['source']+', '+str(n)+(' submitted frame' if n==1 else ' submitted frames')+
            ', receiver observations '+when+', frame offsets (ms) '+json.dumps(offsets))
