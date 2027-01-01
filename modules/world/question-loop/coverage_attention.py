"""Diversify a prefix of an already scored stream of image changes."""
import heapq
import numpy as np


def _area(item):
    w,h=item['width'],item['height']
    width=min(80,w)
    height=max(1,round(h*width/w))
    # A missing intermittent map acknowledgment does not make the same pixels
    # new. This is image coverage only. No world-frame alignment is implied.
    key=tuple(item[k] for k in ('source','width','height','lens','clock','decoder'))
    x,y,r,b=item['box']
    left=max(0,min(round(x*width/w),width-1))
    top=max(0,min(round(y*height/h),height-1))
    right=min(width,max(left+1,round(r*width/w)))
    bottom=min(height,max(top+1,round(b*height/h)))
    return key,(height,width),np.s_[top:bottom,left:right]


def spread(rows,details,prefix=None):
    """Fast lazy greedy ranking. No input deletion, temporal retiming or sensor activation.

    A previous score is always an upper bound on the current score because
    coverage counts only increase. This allows an exact lazy priority queue
    and makes the result independent of the page size.
    """
    if not rows:return [],{}
    if prefix is None:prefix=len(rows)
    queue=[(-row[0],i) for i,row in enumerate(rows)]
    heapq.heapify(queue)
    grids={};facts={};slots={}
    output=[]
    while queue and len(output)<prefix:
        _,i=heapq.heappop(queue)
        score,t,ident,_=rows[i]
        if i not in slots:
            key,shape,area=_area(details[ident])
            if key not in grids:grids[key]=np.zeros(shape,dtype=np.int32)
            slots[i]=grids[key][area]
        counts=slots[i]
        gain=float(np.mean(1./(counts+1)))
        value=score*gain
        if queue and (-value,i)>queue[0]:
            heapq.heappush(queue,(-value,i))
            continue
        facts[ident]=dict(originalRank=i+1,selectionScore=round(value,3),
                          earlierAreaFraction=round(float(np.mean(counts>0)),5))
        counts+=1
        output.append(rows[i])
    if queue:
        output.extend(row for row in rows if row[2] not in facts)
    return output,facts
