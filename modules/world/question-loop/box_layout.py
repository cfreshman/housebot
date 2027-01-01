"""Two-dimensional order of predicted boxes on one original exposure.

Pure read projection. The input is the exact authorized batch or returned page.
No closest-time lookup, inferred object association or cross-frame projection.
"""
from collections import defaultdict
import json
import math
import re
import sqlite3

from question_evidence import canonical, digest
from decision_views import selected_view, parent_region


def _region(eid, rec):
    if rec["question"]["type"] != "box" or rec["answer"]["type"] != "box":
        return None
    if digest(canonical({k:v for k,v in rec.items() if k!="receivedAt"}).encode()) != eid:
        return None
    view=selected_view(rec, None)
    if not view or not view.get("source") or not view.get("observedAt"):
        return None
    if not rec["frame"].get("views") and rec["observedAt"] != view["observedAt"]:
        return None
    crop=view.get("region")
    width,height=view["width"],view["height"]
    if not all(type(v) is int and v>0 for v in (width,height)):
        return None
    if crop is None:
        if view.get("parentSha256"):
            return None
        parent=view["sha256"]
        w,h=width,height
    else:
        parent=view["parentSha256"]
        w,h=crop["parentSize"]
        l,t,r,b=crop["pixelBounds"]
        if (not all(type(v) is int for v in (w,h,l,t,r,b))
                or not (0<=l<r<=w and 0<=t<b<=h)
                or (r-l,b-t)!=(width,height)
                or list(crop["normalized"])!=[l/w,t/h,r/w,b/h]):
            return None
    if not re.fullmatch(r"[a-f0-9]{64}",parent):
        return None
    # Use continuous predicted edges. Pixel membership uses a different,
    # deliberately outward-rounded rectangle in box_pixels.
    norm=parent_region(rec,view)
    edges=tuple(value*scale for value,scale in zip(norm,(w,h,w,h)))
    if not all(math.isfinite(v) for v in edges):
        return None
    clock=view.get("clock") or view.get("captureClock") or {}
    key=(view["source"],view["observedAt"],parent,w,h,view.get("lensEpoch"),
         clock.get("decoderEpoch"),clock.get("transportEpoch"),clock.get("sourcePts"))
    return key,edges


def _axis(rectangles, axis):
    # Compare consecutive centers on each axis. All coordinates stay available
    # for non-neighbors. Distinguish interval containment from an empty gap.
    def center(i):
        box=rectangles[i]
        return (box[axis]+box[axis+2])/2
    order=sorted(range(len(rectangles)),key=center)
    steps=[]
    for i,j in zip(order,order[1:]):
        a,b=rectangles[i],rectangles[j]
        common=min(a[axis+2],b[axis+2])-max(a[axis],b[axis])
        step={"centerDeltaPx":round(center(j)-center(i),3)}
        if common>0:step["overlapPx"]=round(common,3)
        elif common<0:step["gapPx"]=round(-common,3)
        else:step["touching"]=True
        steps.append(step)
    return {"order":order,"betweenNeighbors":steps}


def layout(rows, *, page):
    """IDs are checked against the original receipts, before any display transforms."""
    groups=defaultdict(list)
    for i,(eid,record) in enumerate(rows):
        try:
            value=_region(eid,record)
            if value is None:continue
            key,edges=value
            ref=i if page else record["question"]["id"]
            groups[key].append((ref,edges))
        except (ValueError,KeyError,AttributeError,IndexError,ArithmeticError,TypeError):
            # Incomplete legacy geometry must leave the underlying answers readable.
            continue
    result=[]
    for (source,at,_,w,h,*rest),items in groups.items():
        if len(items)<2:continue
        refs,rectangles=zip(*items)
        result.append({"source":source,"observedAt":at,"parentSizePx":[w,h],
                       ("observationIndexes" if page else "questionIds"):list(refs),
                       "boundsXYXYPx":[[round(v,3) for v in rect] for rect in rectangles],
                       "leftToRightByCenter":_axis(rectangles,0),
                       "topToBottomByCenter":_axis(rectangles,1)})
    if not result:return {}
    return {"boxLayout":{"sameFrameGroups":result,
            "basis":"Predicted boxes on one parent image per group. Order indexes the group's arrays from zero. Values are rounded to 0.001 pixel. Overlap is per axis. Center order alone cannot establish full separation, identity, contact or depth."}}


def batch_layout(db,ids,answers):
    """Use only the just-committed IDs, including in the transient in-memory store."""
    if sum(a["type"]=="box" for a in answers.values())<2:return {}
    selected=list(ids)
    try:
        records=dict(db.execute("SELECT id,receipt FROM decision_evidence WHERE id IN ("+
                                ",".join("?" for _ in selected)+")",selected))
        return layout([(key,json.loads(records[key])) for key in selected],page=False)
    except (sqlite3.Error,KeyError,ValueError,TypeError):
        return {}
