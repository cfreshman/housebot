"""Group observations of the same changing patch, with no claim about what moved."""
from bisect import bisect_left,insort
def match(a,b):
    x,y,r,t=a;X,Y,R,T=b
    n=max(0,min(r,R)-max(x,X))*max(0,min(t,T)-max(y,Y))
    return n / max(1,min((r-x)*(t-y),(R-X)*(T-Y)))
def distinct(rows,details):
    """Prefer the strongest evidence, suppress only spatially and temporally overlapping views.

    Every grouped measurement must overlap the actual representative itself. The group never
    inherits another member's coverage, registration or interpretation.
    """
    from collections import defaultdict
    byview=defaultdict(list);out=[];groups={}
    span=max((row[1]-details[row[2]]['started'] for row in rows),default=0)
    for row in rows:
        score,t,identity,_=row;data=details[identity]
        view=tuple(data[k]for k in ('source','lens','clock','decoder','registration','width','height'))
        seen=byview[view]
        choices=[];first=bisect_left(seen,(data['started'],))
        for end,member in seen[first:]:
            if end>t+span:break
            old=details[member]
            if old['started']>t:continue
            cover=match(old['box'],data['box'])
            if cover>=.5:choices.append((cover,-abs(t-end),member))
        if choices:
            leader=max(choices)[2];groups[leader].append(identity)
        else:
            groups[identity]=[identity];insort(seen,(t,identity));out.append(row)
    return out,groups
def candidates(c,src,start,end,known,horizon):
    sql="""SELECT id,source,at,started,reported,score,phase,json_extract(note,'$.bounds')as bounds,
                 json_extract(note,'$.parentSize[0]')as width,json_extract(note,'$.parentSize[1]')as height,
                 json_extract(note,'$.opticalEpoch.lens')as lens,json_extract(note,'$.opticalEpoch.transport')as clock,
                 json_extract(note,'$.opticalEpoch.decoder')as decoder,json_extract(note,'$.registrationGeneration')as registration
           FROM differences WHERE source=? AND at>=? AND at<? AND reported<=? AND started>=?"""
    return c.execute(sql,(src,start,end,known,horizon))
def evidence(group,details):
    from collections import Counter
    return dict(overlappingMeasurements=len(group),phases=dict(Counter(details[i]['phase']for i in group)),
        meaning='Same-view time and area overlap with the strongest patch. Does not assert common identity or continuous activity.')
