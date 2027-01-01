"""Compare a saved foreground footprint with a later actual exposure.

Receiver time only. All four exposures must have retained same-camera imagery.
The follow-up may have a different crop; only previously measured full cells count.
"""
import numpy as np
import cv2
import sensory_workspace as sw
from appearance_memory import registered,compatible,common,get_pixels,compare
def profile(c,frames,result,index,*,state=None,allowed=()):
    store={}
    current=compare(frames,get_pixels(c,frames,state=state,allowed=allowed),support=store)
    if any(sw.canonical(value)!=sw.canonical(result[key]) for key,value in current.items()):
        raise ValueError('comparison not reproduced')
    pick=current['regions'][index]
    lab,num,xs,ys=store[id(pick)]
    y,x=np.nonzero(lab==num)
    return np.column_stack([xs[x],ys[y],xs[x+1],ys[y+1]])
def distances(c,frames,coords,latest,*,state=None,allowed=()):
    if not compatible(frames+[latest]):raise ValueError('incompatible or repeated view')
    x,y,r,b=common(frames+[latest])
    keep=(coords[:,0]>=x)&(coords[:,1]>=y)&(coords[:,2]<=r)&(coords[:,3]<=b)
    if not keep.any():raise ValueError('no shared complete measurement')
    a,t,u,v=coords[keep].T
    area=(u-a)*(v-t)
    den=(coords[:,2]-coords[:,0])*(coords[:,3]-coords[:,1])
    a=a-x;u=u-x;t=t-y;v=v-y
    def average(image):
        I=cv2.integral(image,sdepth=cv2.CV_64F)
        return (I[v,u]-I[t,u]-I[v,a]+I[t,a])/area[:,None]
    pixels=get_pixels(c,frames+[latest],state=state,allowed=allowed)
    first,middle,last,observed=[average(image)for image in pixels]
    err=np.array([np.mean(np.abs(z-observed),axis=1) for z in (first,middle,last)])
    mean=np.average(err,weights=area,axis=1)
    ordered=np.argsort(err,axis=0,kind='stable')
    best=err.min(axis=0)
    win=(err==best).sum(axis=0)==1
    total=int(area.sum());all_area=int(den.sum())
    nearest=[int(area[win&(ordered[0]==i)].sum())for i in range(3)]
    return dict(source=latest['source'],cameraRegistration=registered(latest)[1],
                evidenceImageId=latest['artifactId'],observedAt=latest['observedAt'],parentSha256=latest['parentSha256'],
                earlierTimes=[v['observedAt']for v in frames],receiverGapSeconds=round(sw.stamp(latest['observedAt'])-sw.stamp(frames[-1]['observedAt']),6),
                matchedCells=len(area),originalCells=len(coords),matchedArea=total,unobservedArea=all_area-total,visibleFraction=round(total/all_area,5),
                errorsRGB=np.round(mean,4).tolist(),closestByArea=nearest,tiedArea=total-sum(nearest),
                note='Raw mean color distance per fully reobserved cell, weighted by area, relative to the three earlier looks in time order. Nearby colors need not mean the same physical object. Unobserved pixels and time gaps are unknown.')

def followups(state,receipt,allowed):
    """Read-only feedback on previously inspected regions. Never advance a claim or recapture imagery."""
    from pathlib import Path
    import time
    checks=[]
    with sw.connection(state)as c:
        for view in receipt.get('observations',[]):
            if view.get('type')!='image':continue
            latest=sw._artifact(c,view['artifactId'],allowed)
            if not registered(latest):continue
            # Only compare original observations. Previously delivered crops
            # or prior model answers can never serve as confirmation.
            candidates=c.execute("""select a.id from artifacts a
                where json_extract(a.doc,'$.kind')='appearance-change'
                and json_extract(a.doc,'$.source')=? and json_extract(a.doc,'$.recordedAt')<=?
                order by a.rowid desc""",(latest['source'],latest['recordedAt']))
            for row in candidates:
                try:
                    old=sw._artifact(c,row[0],allowed)
                    if sw.stamp(old['recordedAt'])>sw.stamp(latest['observedAt']):continue
                    if sw.stamp(old['interval']['startAt'])+3600<=time.time():continue
                    info=old['appearance']
                    if not info.get('selected'):continue
                    record=old['payload']['change']
                    group=[sw._artifact(c,key,allowed) for key in record['imageArtifactIds']]
                    if not compatible(group+[latest]):continue
                    positions=profile(c,group,record,info['regionIndex'],state=state,allowed=allowed)
                    measured=distances(c,group,positions,latest,state=state,allowed=allowed)
                    measured.update(comparisonArtifactId=old['artifactId'],priorAppearance=info['selected']['status'],
                        priorBounds=info['selected']['bounds'],priorEvidenceIds=old['evidenceIds'])
                    checks.append(measured)
                except (ValueError,TypeError,OSError,IndexError,KeyError):
                    # A missing original cannot support a revisit measurement.
                    continue
    return checks


def register(state,db,checks,allowed):
    """Add a separate numerical observation, preserving both source receipts."""
    if not checks:return []
    sources=list(dict.fromkeys(r['source'] for r in checks))
    sw._scope(sources,allowed)
    end=max((r['observedAt']for r in checks),key=sw.stamp)
    start=min((r['earlierTimes'][0]for r in checks),key=sw.stamp)
    rid=sw._sha(['appearance-followup-v1',checks])
    request=sw.envelope('appearance-followup',rid,sources,end,interval={'startAt':start,'endAt':end})
    items=[];output=[]
    with sw.connection(state,True)as c:
        for slot,check in enumerate(checks):
            old_id=check['comparisonArtifactId'];new_id=check['evidenceImageId']
            prior=sw._artifact(c,old_id,allowed);later=sw._artifact(c,new_id,allowed)
            if (prior['kind']!='appearance-change' or later['kind']!='image'
                or later['source']!=check['source'] or prior['source']!=check['source']
                or later['parentSha256']!=check['parentSha256'] or later['observedAt']!=check['observedAt']
                or prior['appearance']['observedAt']!=check['earlierTimes']
                or prior['evidenceIds']!=check['priorEvidenceIds']):
                raise ValueError('source evidence changed during followup')
            entry=sw.add(c,request,'appearance-followup',slot,{},parents=[old_id,new_id],
                source=check['source'],observed_at=check['observedAt'],revisit=check,
                interval=dict(startAt=check['earlierTimes'][0],endAt=check['observedAt']),
                basis='Later appearance measured at previously changed cells. No semantic assertion.')
            items.append(entry);request['observations'].append(sw.compact(entry))
            request['evidenceIds'].extend(entry['evidenceIds'])
            output.append({**check,'artifactId':entry['artifactId'],'senseRequestId':rid,'evidenceIds':entry['evidenceIds']})
        sw.finish(c,request,'Reobserved image cells. Use artifact IDs for numerical comparisons. Identity and any intervening activity remain separate.')
    if db is not None:sw._new_evidence(db,state,items,allowed)
    return output

